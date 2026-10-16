"""RabbitMQ worker message handler for standalone STEM visual generation jobs."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final
from uuid import NAMESPACE_URL, uuid5

from app.messaging.publisher import MessagePublisher
from app.schemas.jobs import BaseJobMessage
from app.schemas.stem_visual import (
    VISUAL_GENERATE_COMPLETED_ROUTING_KEY,
    VISUAL_GENERATE_DECIDED_ROUTING_KEY,
    VISUAL_GENERATE_FAILED_ROUTING_KEY,
    VISUAL_GENERATE_PROGRESS_ROUTING_KEY,
    ArtifactRef,
    FinalQuestionSnapshot,
    Necessity,
    VisualGenerationCompleted,
    VisualGenerationDecided,
    VisualGenerationFailed,
    VisualGenerationProgress,
    VisualGenerationRequested,
    VisualPolicy,
    VisualStatus,
)
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.production import ProductionVisualExecutor


class VisualGenerationHandler:
    """Consumes VisualGenerationRequested jobs, runs G0-G10 pipeline, and emits outcome events."""

    def __init__(
        self,
        pipeline: StemVisualPipeline,
        event_publisher: MessagePublisher,
        snapshot_loader: Callable[[ArtifactRef], Awaitable[bytes]] | None = None,
        v2_executor: ProductionVisualExecutor | None = None,
    ) -> None:
        self._pipeline = pipeline
        self._event_publisher = event_publisher
        self._snapshot_loader = snapshot_loader
        self._v2_executor = v2_executor

    async def handle(self, job: VisualGenerationRequested) -> None:
        """Execute independent visual generation workflow."""
        if job.schema_version == 2 and self._v2_executor is not None:
            route, event = await self._v2_executor.execute(job)
            await self._event_publisher.publish(route, event)
            return
        if (
            job.schema_version == 2
            and job.snapshot_hash_profile == "stem-snapshot-draft-1"
        ):
            await self._fail_binding(job, "VISUAL_V2_INTEGRATION_DISABLED")
            return
        binding = self._event_binding(job)
        if (
            job.schema_version == 2
            and job.deadline_at
            and job.deadline_at <= datetime.now(UTC)
        ):
            await self._fail_binding(job, "OPERATION_DEADLINE_EXCEEDED")
            return
        snapshot = job.question_snapshot
        if snapshot is None and job.snapshot_artifact_ref:
            try:
                ref = job.snapshot_artifact_ref
                if self._snapshot_loader:
                    raw = await self._snapshot_loader(ref)
                elif job.schema_version == 1:
                    raw = Path(ref.object_key).read_bytes()
                else:
                    await self._fail_binding(job, "SNAPSHOT_RESOLVER_NOT_CONFIGURED")
                    return
                if hashlib.sha256(raw).hexdigest() != ref.checksum_sha256.lower():
                    await self._fail_binding(job, "SNAPSHOT_BYTES_CHECKSUM_MISMATCH")
                    return
                snapshot = FinalQuestionSnapshot.model_validate(json.loads(raw))
            except (OSError, ValueError, UnicodeError):
                await self._fail_binding(job, "SNAPSHOT_SOURCE_MISSING_OR_CORRUPT")
                return
        if snapshot is None:
            await self._fail_binding(job, "SNAPSHOT_SOURCE_UNRESOLVED")
            return
        if job.schema_version == 2:
            # Existing Python profile is explicit; cross-language production profile
            # must be agreed and implemented before it can be accepted here.
            if job.snapshot_hash_profile != "python-json-v1":
                await self._fail_binding(job, "UNSUPPORTED_SNAPSHOT_HASH_PROFILE")
                return
            actual = (
                snapshot.job_id,
                snapshot.sequence,
                snapshot.backend_question_id,
                snapshot.question_version,
                snapshot.snapshot_hash,
            )
            expected = (
                str(job.assignment_job_id),
                job.source_sequence,
                str(job.question_id),
                job.question_version,
                job.question_snapshot_hash,
            )
            if actual != expected:
                await self._fail_binding(job, "QUESTION_BINDING_MISMATCH")
                return
            visual_id = str(job.visual_id)
            visual_version = job.visual_version
        elif job.source_visual:
            visual_id = job.source_visual.source_visual_id
            visual_version = job.source_visual.source_visual_version + 1
        else:
            visual_id = f"vis_{job.job_id}"
            visual_version = 1

        await self._event_publisher.publish(
            VISUAL_GENERATE_PROGRESS_ROUTING_KEY,
            VisualGenerationProgress.model_validate(
                {
                    **binding,
                    **({"visual_id": visual_id} if job.schema_version == 1 else {}),
                    "stage": "NEED_ASSESSMENT",
                    "attempt": 1,
                }
            ),
        )

        # 3. Run full G0-G10 visual pipeline
        result = await self._pipeline.run_full_pipeline(
            snapshot=snapshot,
            policy=job.visual_policy,
            expected_hash=(
                job.question_snapshot_hash
                if job.schema_version == 2
                else snapshot.snapshot_hash
            ),
            job_id=str(job.job_id),
            visual_id=visual_id,
            visual_version=visual_version,
        )

        # 4. Handle terminal decision outcomes (non-artifact outcomes)
        decision_statuses: Final[set[VisualStatus]] = {
            VisualStatus.NOT_REQUIRED,
            VisualStatus.DISABLED,
            VisualStatus.UNSUPPORTED,
            VisualStatus.BLOCKED_BY_QUESTION,
            VisualStatus.STALE,
        }

        if result.status in decision_statuses:
            await self._event_publisher.publish(
                VISUAL_GENERATE_DECIDED_ROUTING_KEY,
                VisualGenerationDecided.model_validate(
                    {
                        **binding,
                        **(
                            {
                                "question_snapshot_hash": result.snapshot_hash,
                                "question_version": snapshot.question_version,
                            }
                            if job.schema_version == 1
                            else {}
                        ),
                        "message_id": uuid5(
                            NAMESPACE_URL, f"visual:{job.job_id}:decided"
                        ),
                        "status": result.status,
                        "necessity": result.necessity,
                        "decision_reason": result.reason
                        or f"Visual status decided: {result.status}",
                        "detail_code": result.detail_code,
                    }
                ),
            )
            return

        # 5. Handle successful review-required completed outcome
        if (
            result.is_successful
            and result.status == VisualStatus.REVIEW_REQUIRED
            and result.manifest
        ):
            if job.schema_version == 2 and (
                result.manifest.question_id != str(job.question_id)
                or result.manifest.question_version != job.question_version
                or result.manifest.question_snapshot_hash != job.question_snapshot_hash
                or result.manifest.visual_id != job.visual_id
                or result.manifest.visual_version != job.visual_version
            ):
                await self._fail_binding(job, "MANIFEST_BINDING_MISMATCH", stage="G10")
                return
            await self._event_publisher.publish(
                VISUAL_GENERATE_COMPLETED_ROUTING_KEY,
                VisualGenerationCompleted.model_validate(
                    {
                        **binding,
                        "message_id": uuid5(
                            NAMESPACE_URL, f"visual:{job.job_id}:completed"
                        ),
                        "manifest": result.manifest,
                        **(
                            {"necessity": result.necessity}
                            if job.schema_version == 2
                            else {}
                        ),
                    }
                ),
            )
            return

        # 6. Handle failed outcome
        await self._event_publisher.publish(
            VISUAL_GENERATE_FAILED_ROUTING_KEY,
            VisualGenerationFailed.model_validate(
                {
                    **binding,
                    **(
                        {
                            "visual_id": visual_id,
                            "question_snapshot_hash": result.snapshot_hash
                            or snapshot.snapshot_hash,
                            "question_version": snapshot.question_version,
                        }
                        if job.schema_version == 1
                        else {}
                    ),
                    "message_id": uuid5(NAMESPACE_URL, f"visual:{job.job_id}:failed"),
                    "necessity": result.necessity,
                    "failed_stage": result.failed_stage or "PIPELINE",
                    "gate_id": result.gate_id,
                    "error_code": result.error_code or "VISUAL_GENERATION_FAILED",
                    "detail_code": result.detail_code,
                }
            ),
        )

    async def handle_terminal_failure(
        self,
        job: BaseJobMessage,
        error: Exception,
    ) -> None:
        """Handle fatal transport / execution errors."""
        if not isinstance(job, VisualGenerationRequested):
            return

        await self._fail_binding(
            job,
            "UNCAUGHT_WORKER_EXCEPTION",
            stage="TRANSPORT",
            error_code=type(error).__name__,
        )

    @staticmethod
    def _event_binding(job: VisualGenerationRequested) -> dict[str, Any]:
        """Echo trusted request binding, preserving legacy event shapes."""
        result: dict[str, Any] = {
            "job_id": job.job_id,
            "correlation_id": job.correlation_id,
        }
        if job.schema_version == 2:
            fields = (
                "schema_version",
                "operation_id",
                "assignment_job_id",
                "source_sequence",
                "question_id",
                "question_version",
                "question_snapshot_hash",
                "snapshot_hash_profile",
                "visual_id",
                "visual_version",
            )
            result.update({field: getattr(job, field) for field in fields})
        return result

    async def _fail_binding(
        self,
        job: VisualGenerationRequested,
        detail_code: str,
        stage: str = "G0",
        error_code: str = "VISUAL_INPUT_INVALID",
    ) -> None:
        """Publish typed failure with expected identities even if loading failed."""
        binding = self._event_binding(job)
        if job.schema_version == 1:
            binding.update(
                visual_id=f"vis_{job.job_id}",
                question_snapshot_hash="unknown",
                question_version=1,
            )
        await self._event_publisher.publish(
            VISUAL_GENERATE_FAILED_ROUTING_KEY,
            VisualGenerationFailed(
                **binding,
                message_id=uuid5(NAMESPACE_URL, f"visual:{job.job_id}:failed"),
                necessity=(
                    Necessity.REQUIRED
                    if job.visual_policy == VisualPolicy.REQUIRED
                    else None
                ),
                failed_stage=stage,
                gate_id=stage if stage.startswith("G") else None,
                error_code=error_code,
                detail_code=detail_code,
            ),
        )
