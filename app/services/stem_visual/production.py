"""Visual v2 integration: exact Backend profile, immutable manifest and event recovery."""

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, cast
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel

from app.schemas.stem_visual import (
    VISUAL_GENERATE_COMPLETED_ROUTING_KEY,
    VISUAL_GENERATE_DECIDED_ROUTING_KEY,
    VISUAL_GENERATE_FAILED_ROUTING_KEY,
    AngleValueConstraint,
    ArtifactRef,
    FinalQuestionSnapshot,
    Necessity,
    ProblemData,
    SnapshotSemanticCheckpoint,
    SnapshotSolutionMethod,
    VisualGenerationCompleted,
    VisualGenerationDecided,
    VisualGenerationFailed,
    VisualGenerationRequested,
    VisualPolicy,
    VisualRequirement,
    VisualResultManifest,
    VisualSpec,
    VisualStatus,
    VisualVerificationReport,
)
from app.services.stem_visual.construction_rewriter import ConstructionRewriterProtocol
from app.services.stem_visual.font_profile import FONT_HASH
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.shared_store import SharedVisualStore
from app.services.stem_visual.snapshot_adapter import (
    DefaultSnapshotAdapter,
    compute_canonical_snapshot_hash,
)
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.taxonomy import classify_visual
from app.services.stem_visual.wire_profile import (
    PROFILE_ID,
    canonical_bytes,
    canonical_hash,
    load_wire,
)
from app.services.stem_visual_stages import (
    RenderResult,
    SnapshotEligibilityResult,
    StoredArtifactsResult,
    VisualRendererProtocol,
)


def wire_dict(model: Any) -> dict[str, Any]:
    """Serialize JSON-compatible DTO values without decimal/object repr conversion."""
    return cast(dict[str, Any], load_wire(model.model_dump_json()))


def _wire_keys(model: type[BaseModel]) -> set[str]:
    return {field.alias or name for name, field in model.model_fields.items()}


def typed_snapshot_view(raw: dict[str, Any]) -> dict[str, Any]:
    """Snapshot payload for the strict DTO, with the essay rubric cut to what it models.

    The grading contract grows on its own (common pitfalls, alternative methods, grading
    notes...) and nothing in the rubric is drawn, so a field this worker does not know must
    not block the figure. The hash is checked on ``raw``, which is left untouched.

    Args:
        raw: Decoded snapshot whose hash has already been verified.

    Returns:
        A copy of ``raw`` accepted by ``FinalQuestionSnapshot``.

    Raises:
        ValueError: When a legacy checkpoint alias disagrees with ``expectedOutcome``.
    """
    view = cast(dict[str, Any], load_wire(canonical_bytes(raw)))
    method = view.get("solutionMethod")
    if not isinstance(method, dict):
        return view
    method_keys = _wire_keys(SnapshotSolutionMethod)
    checkpoint_keys = _wire_keys(SnapshotSemanticCheckpoint)
    checkpoints = []
    for checkpoint in method.get("checkpoints") or []:
        for alias in ("expected_outcome", "solutionKey"):
            if alias in checkpoint and checkpoint[alias] != checkpoint.get(
                "expectedOutcome"
            ):
                raise ValueError("CONFLICTING_CHECKPOINT_ALIAS")
        checkpoints.append(
            {k: v for k, v in checkpoint.items() if k in checkpoint_keys}
        )
    view["solutionMethod"] = {
        **{k: v for k, v in method.items() if k in method_keys},
        "checkpoints": checkpoints,
    }
    return view


class BoundSnapshotAdapter(DefaultSnapshotAdapter):
    """Verify already decoded raw profile against the exact immutable typed snapshot."""

    def __init__(self, snapshot: FinalQuestionSnapshot, raw_hash: str) -> None:
        self.snapshot = snapshot
        self.raw_hash = raw_hash

    def adapt_and_verify(
        self, snapshot: FinalQuestionSnapshot, expected_hash: str | None = None
    ) -> SnapshotEligibilityResult:
        """Reuse completeness gates without substituting legacy hashing for the wire profile."""
        if (
            snapshot != self.snapshot
            or snapshot.snapshot_hash != self.raw_hash
            or expected_hash != self.raw_hash
        ):
            return SnapshotEligibilityResult(
                is_eligible=False,
                snapshot=snapshot,
                rejection_reason="Snapshot profile/identity mismatch",
                detail_code="QUESTION_DATA_REVISION_MISMATCH",
            )
        legacy_hash = compute_canonical_snapshot_hash(snapshot)
        result = super().adapt_and_verify(
            snapshot.model_copy(update={"snapshot_hash": legacy_hash}), legacy_hash
        )
        return replace(result, snapshot=snapshot, canonical_hash=self.raw_hash)


class BoundArtifactStore:
    """Commit complete artifacts with Backend-required bindings before ready events."""

    def __init__(
        self,
        shared: SharedVisualStore,
        job: VisualGenerationRequested,
        snapshot_ref: ArtifactRef,
        raw_snapshot: dict[str, Any],
        renderer_version: str,
        config_version: str,
        renderer_image_id: str,
    ) -> None:
        self.shared, self.job = shared, job
        self.snapshot_ref, self.raw_snapshot = snapshot_ref, raw_snapshot
        self.renderer_version, self.config_version = renderer_version, config_version
        self.renderer_image_id = renderer_image_id
        self.manifest_ref: ArtifactRef | None = None

    async def persist_visual_artifacts(
        self,
        job_id: str,
        visual_id: str,
        visual_version: int,
        snapshot: FinalQuestionSnapshot,
        problem_data: ProblemData,
        requirement: VisualRequirement,
        spec: VisualSpec,
        render_result: RenderResult,
        verification_reports: tuple[VisualVerificationReport, ...],
        status: VisualStatus = VisualStatus.REVIEW_REQUIRED,
    ) -> StoredArtifactsResult:
        """Create all bytes then commit manifest last; conflicting bytes never overwrite."""
        job = self.job
        prefix = self.shared.prefix(job)
        data = {
            "problem_data": wire_dict(problem_data),
            "requirement": wire_dict(requirement),
            "spec": wire_dict(spec),
        }
        refs = {}
        for name, value in data.items():
            refs[name] = await self.shared.commit(
                prefix + name + ".json", canonical_bytes(value), "application/json"
            )
        render = render_result
        if render.mime_type != "image/svg+xml":
            raise ValueError("Only SVG output is supported")
        output = await self.shared.commit(
            prefix + "output.svg",
            render.output_bytes,
            "image/svg+xml",
            (int(render.width), int(render.height)),
        )

        def _to_uuid(val: Any) -> UUID | None:
            if val is None:
                return None
            if isinstance(val, UUID):
                return val
            try:
                return UUID(str(val))
            except (ValueError, TypeError, AttributeError):
                return None

        reports = tuple(
            report.model_copy(
                update={
                    "operation_id": _to_uuid(job.operation_id),
                    "question_id": _to_uuid(job.question_id),
                    "question_version": job.question_version,
                    "question_snapshot_hash": job.question_snapshot_hash,
                    "visual_id": _to_uuid(job.visual_id),
                    "visual_version": job.visual_version,
                    "rule_codes": (
                        tuple(report.rule_codes)
                        if report.rule_codes
                        else tuple(
                            {
                                "G7": ["OUT-01", "OUT-02", "REN-05"],
                                "G8": ["OUT-03"],
                                "G9": ["OUT-04"],
                            }.get(report.gate_id, ["OUT-01"])
                        )
                    ),
                }
            )
            for report in verification_reports
        )
        report_ref = await self.shared.commit(
            prefix + "reports.json",
            canonical_bytes([wire_dict(r) for r in reports]),
            "application/json",
        )
        necessity = requirement.necessity
        audit = {
            "operationId": (
                str(job.operation_id) if job.operation_id is not None else None
            ),
            "questionSnapshotHash": job.question_snapshot_hash,
            "rendererVersion": self.renderer_version,
            "configVersion": self.config_version,
            "rendererImageId": self.renderer_image_id,
            "fontSha256": FONT_HASH,
            "visualFamilies": [
                family.value for family in classify_visual(problem_data)
            ],
        }
        audit_ref = await self.shared.commit(
            prefix + "audit.json", canonical_bytes(audit), "application/json"
        )
        manifest = VisualResultManifest(
            schema_version=2,
            operation_id=job.operation_id,
            assignment_job_id=job.assignment_job_id,
            source_sequence=job.source_sequence,
            snapshot_hash_profile=job.snapshot_hash_profile,
            visual_id=str(job.visual_id),
            visual_version=job.visual_version,
            question_id=str(job.question_id) if job.question_id is not None else None,
            question_version=job.question_version,
            question_snapshot_hash=str(job.question_snapshot_hash),
            necessity=necessity,
            template_id=problem_data.visual_template
            or (
                "function_graph_v1"
                if problem_data.domain == "math.function_graph"
                else (
                    "variation_table_v1"
                    if problem_data.domain == "math.variation_table"
                    else (
                        "general_triangle_v1"
                        if any(
                            isinstance(c, AngleValueConstraint)
                            for c in problem_data.constraints
                        )
                        else "right_triangle_two_legs_hypotenuse_v1"
                    )
                )
            ),
            template_version="1",
            config_version=self.config_version,
            renderer_version=self.renderer_version,
            problem_hash=canonical_hash(data["problem_data"]),
            requirement_hash=canonical_hash(data["requirement"]),
            spec_hash=canonical_hash(data["spec"]),
            input_hash=canonical_hash(data["spec"]),
            output_hash=output.checksum_sha256,
            status=VisualStatus.REVIEW_REQUIRED,
            snapshot_ref=self.snapshot_ref,
            problem_ref=refs["problem_data"],
            requirement_ref=refs["requirement"],
            spec_ref=refs["spec"],
            report_ref=report_ref,
            audit_ref=audit_ref,
            output_ref=output,
            verification_reports=reports,
        )
        self.manifest_ref = await self.shared.commit(
            prefix + "manifest.json",
            canonical_bytes(wire_dict(manifest)),
            "application/json",
        )
        return StoredArtifactsResult(is_successful=True, manifest=manifest)


class ProductionVisualExecutor:
    """Bind a pipeline per request and persist replayable terminal outcomes."""

    def __init__(
        self,
        shared: SharedVisualStore,
        renderer: VisualRendererProtocol,
        renderer_version: str = "1",
        config_version: str = "1",
        construction_rewriter: ConstructionRewriterProtocol | None = None,
    ) -> None:
        self.shared, self.renderer = shared, renderer
        self.renderer_version, self.config_version = renderer_version, config_version
        self.construction_rewriter = construction_rewriter

    async def execute(self, job: VisualGenerationRequested) -> tuple[str, Any]:
        """Recover committed outcomes or run against one exact snapshot reservation."""
        binding_fields = (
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
        binding = {field: getattr(job, field) for field in binding_fields}
        binding.update(
            job_id=job.job_id,
            correlation_id=job.correlation_id,
            requested_at=job.requested_at,
        )
        request_hash = canonical_hash(
            {
                k: v
                for k, v in wire_dict(job).items()
                if k not in ("messageId", "requestedAt")
            }
        )
        prefix = self.shared.prefix(job)
        # Reservation receipt rejects changed input even if the terminal event is not yet available.
        await self.shared.commit(
            prefix + "request.json",
            canonical_bytes({"requestHash": request_hash}),
            "application/json",
        )
        event_key = prefix + "outcome.json"
        prior = await self.shared.storage.get_object_if_exists(event_key)
        if prior is not None:
            saved = load_wire(prior)
            if saved["requestHash"] != request_hash:
                raise ValueError("Operation replay input conflict")
            route = saved["routingKey"]
            event: (
                VisualGenerationCompleted
                | VisualGenerationDecided
                | VisualGenerationFailed
            )
            if route == VISUAL_GENERATE_COMPLETED_ROUTING_KEY:
                event = VisualGenerationCompleted.model_validate(saved["event"])
            elif route == VISUAL_GENERATE_DECIDED_ROUTING_KEY:
                event = VisualGenerationDecided.model_validate(saved["event"])
            elif route == VISUAL_GENERATE_FAILED_ROUTING_KEY:
                event = VisualGenerationFailed.model_validate(saved["event"])
            else:
                raise ValueError("Stored outcome has unknown routing key")
            if event.job_id != job.job_id or event.operation_id != job.operation_id:
                raise ValueError("Stored outcome binding mismatch")
            if isinstance(event, VisualGenerationCompleted):
                if event.manifest_ref is None:
                    raise ValueError("Stored outcome is missing manifest reference")
                await self.shared.read(event.manifest_ref, job)
                for ref in (
                    event.manifest.output_ref,
                    event.manifest.snapshot_ref,
                    event.manifest.problem_ref,
                    event.manifest.requirement_ref,
                    event.manifest.spec_ref,
                    event.manifest.report_ref,
                    event.manifest.audit_ref,
                ):
                    if ref is not None:
                        await self.shared.read(ref, job)
            return saved["routingKey"], event
        try:
            if job.snapshot_hash_profile != PROFILE_ID:
                raise ValueError("UNSUPPORTED_SNAPSHOT_HASH_PROFILE")
            if job.deadline_at is None or job.deadline_at <= datetime.now(UTC):
                raise ValueError("OPERATION_DEADLINE_EXCEEDED")
            if job.snapshot_artifact_ref:
                if job.snapshot_artifact_ref.mime_type != "application/json":
                    raise ValueError("SNAPSHOT_MIME_MISMATCH")
                raw = load_wire(await self.shared.read(job.snapshot_artifact_ref, job))
                snapshot_ref = job.snapshot_artifact_ref
            elif job.question_snapshot is not None:
                raw = wire_dict(job.question_snapshot)
                snapshot_ref = await self.shared.commit(
                    prefix + "snapshot.json", canonical_bytes(raw), "application/json"
                )
            else:
                raise ValueError("SNAPSHOT_SOURCE_MISSING")
            if not isinstance(raw, dict):
                raise ValueError("INVALID_SNAPSHOT_OR_ARTIFACT")
            digest = canonical_hash(
                {k: v for k, v in raw.items() if k != "snapshotHash"}
            )
            expected = {
                "jobId": str(job.assignment_job_id),
                "sequence": job.source_sequence,
                "backendQuestionId": str(job.question_id),
                "questionVersion": job.question_version,
                "snapshotHash": job.question_snapshot_hash,
            }
            if digest != job.question_snapshot_hash or any(
                raw.get(k) != v for k, v in expected.items()
            ):
                raise ValueError("QUESTION_BINDING_MISMATCH")
            typed_raw = typed_snapshot_view(raw)
            snapshot = FinalQuestionSnapshot.model_validate(typed_raw)
            store = BoundArtifactStore(
                self.shared,
                job,
                snapshot_ref,
                raw,
                self.renderer_version,
                self.config_version,
                getattr(self.renderer, "image", "fixture-only"),
            )
            pipeline = StemVisualPipeline(
                snapshot_adapter=BoundSnapshotAdapter(snapshot, digest),
                renderer=self.renderer,
                artifact_store=store,
                verifier=StrictTriangleSvgVerifier(),
                construction_rewriter=self.construction_rewriter,
            )
            result = await pipeline.run_full_pipeline(
                snapshot=snapshot,
                policy=job.visual_policy,
                expected_hash=str(job.question_snapshot_hash),
                job_id=str(job.job_id),
                visual_id=str(job.visual_id),
                visual_version=job.visual_version,
            )
            if job.deadline_at is not None and datetime.now(UTC) > job.deadline_at:
                route = VISUAL_GENERATE_DECIDED_ROUTING_KEY
                event = VisualGenerationDecided(
                    **binding,
                    status=VisualStatus.STALE,
                    necessity=result.necessity,
                    decision_reason="Operation deadline elapsed before completion",
                    detail_code="OPERATION_DEADLINE_EXCEEDED",
                )
            elif result.status == VisualStatus.REVIEW_REQUIRED and result.manifest:
                route = VISUAL_GENERATE_COMPLETED_ROUTING_KEY
                event = VisualGenerationCompleted(
                    **binding,
                    manifest=result.manifest,
                    manifest_ref=store.manifest_ref,
                    necessity=result.necessity,
                )
            elif result.status in {
                VisualStatus.NOT_REQUIRED,
                VisualStatus.DISABLED,
                VisualStatus.UNSUPPORTED,
                VisualStatus.BLOCKED_BY_QUESTION,
                VisualStatus.STALE,
            }:
                route = VISUAL_GENERATE_DECIDED_ROUTING_KEY
                event = VisualGenerationDecided(
                    **binding,
                    status=result.status,
                    necessity=result.necessity,
                    decision_reason=result.reason or result.status.value,
                    detail_code=result.detail_code,
                )
            else:
                route = VISUAL_GENERATE_FAILED_ROUTING_KEY
                event = VisualGenerationFailed(
                    **binding,
                    necessity=result.necessity,
                    failed_stage=result.failed_stage or "PIPELINE",
                    gate_id=result.gate_id,
                    error_code=result.error_code or "VISUAL_GENERATION_FAILED",
                    detail_code=result.detail_code,
                )
        except ValueError as error:
            route = VISUAL_GENERATE_FAILED_ROUTING_KEY
            event = VisualGenerationFailed(
                **binding,
                necessity=(
                    Necessity.REQUIRED
                    if job.visual_policy == VisualPolicy.REQUIRED
                    else None
                ),
                failed_stage="G0",
                gate_id="G0",
                error_code="VISUAL_INPUT_INVALID",
                detail_code=(
                    str(error)
                    if str(error)
                    in {
                        "UNSUPPORTED_SNAPSHOT_HASH_PROFILE",
                        "OPERATION_DEADLINE_EXCEEDED",
                        "SNAPSHOT_MIME_MISMATCH",
                        "QUESTION_BINDING_MISMATCH",
                        "CONFLICTING_CHECKPOINT_ALIAS",
                    }
                    else "INVALID_SNAPSHOT_OR_ARTIFACT"
                ),
            )
        # Persist exact wire bytes, including stable timestamp/identity, before attempting broker publication.
        event = event.model_copy(
            update={"message_id": uuid5(NAMESPACE_URL, f"{job.operation_id}:{route}")}
        )
        encoded = wire_dict(event)
        for field in ("integrationRiskId",):
            encoded.pop(field, None)
        await self.shared.commit(
            event_key,
            canonical_bytes(
                {"requestHash": request_hash, "routingKey": route, "event": encoded}
            ),
            "application/json",
        )
        return route, event
