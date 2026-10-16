"""Integration tests for STEM Visual Worker Handler, full pipeline and event publishing."""

import hashlib
from uuid import uuid4

import pytest
from app.messaging.publisher import MessagePublisher
from app.schemas.assignment_generation import QuestionKind, VerificationStatus
from app.schemas.stem_visual import (
    VISUAL_GENERATE_COMPLETED_ROUTING_KEY,
    VISUAL_GENERATE_DECIDED_ROUTING_KEY,
    FinalQuestionSnapshot,
    SnapshotMcqChoice,
    VisualGenerationCompleted,
    VisualGenerationDecided,
    VisualGenerationRequested,
    VisualPolicy,
    VisualStatus,
)
from app.services.stem_visual.artifact_store import LocalArtifactStore
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.snapshot_adapter import compute_canonical_snapshot_hash
from app.workers.handlers.visual_generation_handler import VisualGenerationHandler


class FakeMessagePublisher(MessagePublisher):
    """Test fake message publisher capturing emitted events."""

    def __init__(self) -> None:
        self.published_events: list[tuple[str, object]] = []

    async def publish(self, routing_key: str, message: object) -> None:
        self.published_events.append((routing_key, message))


def make_snapshot(stem: str) -> FinalQuestionSnapshot:
    draft = FinalQuestionSnapshot(
        job_id="job_worker_test",
        sequence=1,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem=stem,
        choices=(
            SnapshotMcqChoice(label="A", content="5 cm"),
            SnapshotMcqChoice(label="B", content="6 cm"),
        ),
        correct_labels=("A",),
        final_answer="5 cm",
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="temp",
    )
    chash = compute_canonical_snapshot_hash(draft)
    return FinalQuestionSnapshot(
        job_id="job_worker_test",
        sequence=1,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem=stem,
        choices=(
            SnapshotMcqChoice(label="A", content="5 cm"),
            SnapshotMcqChoice(label="B", content="6 cm"),
        ),
        correct_labels=("A",),
        final_answer="5 cm",
        verification_status=VerificationStatus.PASSED,
        snapshot_hash=chash,
    )


@pytest.mark.asyncio
class TestStemVisualWorkerIntegration:
    """End-to-end integration tests for VisualGenerationHandler and message contracts."""

    async def test_worker_handles_supported_visual_and_emits_completed(self, tmp_path):
        """Supported triangle request completes G0-G10 and publishes COMPLETED with manifest."""
        publisher = FakeMessagePublisher()
        store = LocalArtifactStore(base_dir=tmp_path / "artifacts")
        pipeline = StemVisualPipeline(artifact_store=store)
        handler = VisualGenerationHandler(pipeline=pipeline, event_publisher=publisher)

        snapshot = make_snapshot(
            "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC."
        )
        job_id = str(uuid4())
        corr_id = str(uuid4())

        job = VisualGenerationRequested(
            job_id=job_id,
            correlation_id=corr_id,
            idempotency_key=f"idemp_{job_id}",
            question_snapshot=snapshot,
            visual_policy=VisualPolicy.REQUIRED,
        )

        await handler.handle(job)

        routing_keys = [rk for rk, _ in publisher.published_events]
        assert VISUAL_GENERATE_COMPLETED_ROUTING_KEY in routing_keys

        completed_event = next(
            msg
            for rk, msg in publisher.published_events
            if rk == VISUAL_GENERATE_COMPLETED_ROUTING_KEY
        )
        assert isinstance(completed_event, VisualGenerationCompleted)
        assert completed_event.manifest.status == VisualStatus.REVIEW_REQUIRED
        assert completed_event.manifest.output_ref is not None

    async def test_worker_handles_nonvisual_policy_and_emits_decided(self):
        """AUTO policy on non-visual algebra question emits DECIDED (NOT_REQUIRED)."""
        publisher = FakeMessagePublisher()
        pipeline = StemVisualPipeline()
        handler = VisualGenerationHandler(pipeline=pipeline, event_publisher=publisher)

        snapshot = make_snapshot("Giải phương trình bậc hai sau: x^2 - 5x + 6 = 0.")
        job_id = str(uuid4())
        corr_id = str(uuid4())

        job = VisualGenerationRequested(
            job_id=job_id,
            correlation_id=corr_id,
            idempotency_key=f"idemp_{job_id}",
            question_snapshot=snapshot,
            visual_policy=VisualPolicy.AUTO,
        )

        await handler.handle(job)

        routing_keys = [rk for rk, _ in publisher.published_events]
        assert VISUAL_GENERATE_DECIDED_ROUTING_KEY in routing_keys

        decided_event = next(
            msg
            for rk, msg in publisher.published_events
            if rk == VISUAL_GENERATE_DECIDED_ROUTING_KEY
        )
        assert isinstance(decided_event, VisualGenerationDecided)
        assert decided_event.status == VisualStatus.NOT_REQUIRED

    async def test_worker_handles_snapshot_artifact_ref_input(self, tmp_path):
        """Worker resolves snapshot from snapshot_artifact_ref.object_key file reference."""

        from app.schemas.stem_visual import ArtifactRef

        publisher = FakeMessagePublisher()
        store = LocalArtifactStore(base_dir=tmp_path / "artifacts")
        pipeline = StemVisualPipeline(artifact_store=store)
        handler = VisualGenerationHandler(pipeline=pipeline, event_publisher=publisher)

        snapshot = make_snapshot(
            "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC."
        )
        ref_file = tmp_path / "snapshot.json"
        ref_file.write_text(snapshot.model_dump_json(), encoding="utf-8")

        artifact_ref = ArtifactRef(
            object_key=str(ref_file.as_posix()),
            mime_type="application/json",
            checksum_sha256=hashlib.sha256(ref_file.read_bytes()).hexdigest(),
        )

        job_id = str(uuid4())
        job = VisualGenerationRequested(
            job_id=job_id,
            correlation_id=str(uuid4()),
            idempotency_key=f"idemp_{job_id}",
            snapshot_artifact_ref=artifact_ref,
            visual_policy=VisualPolicy.REQUIRED,
        )

        await handler.handle(job)

        completed_event = next(
            msg
            for rk, msg in publisher.published_events
            if rk == VISUAL_GENERATE_COMPLETED_ROUTING_KEY
        )
        assert isinstance(completed_event, VisualGenerationCompleted)
        assert completed_event.manifest.status == VisualStatus.REVIEW_REQUIRED

    async def test_worker_handles_regenerate_source_visual_and_bumps_version(
        self, tmp_path
    ):
        """Worker bumps visual_version when job.source_visual is provided."""
        from app.schemas.stem_visual import SourceVisualIdentity

        publisher = FakeMessagePublisher()
        store = LocalArtifactStore(base_dir=tmp_path / "artifacts")
        pipeline = StemVisualPipeline(artifact_store=store)
        handler = VisualGenerationHandler(pipeline=pipeline, event_publisher=publisher)

        snapshot = make_snapshot(
            "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC."
        )
        job_id = str(uuid4())
        job = VisualGenerationRequested(
            job_id=job_id,
            correlation_id=str(uuid4()),
            idempotency_key=f"idemp_{job_id}",
            question_snapshot=snapshot,
            visual_policy=VisualPolicy.REQUIRED,
            source_visual=SourceVisualIdentity(
                source_visual_id="vis_existing_triangle",
                source_visual_version=2,
            ),
        )

        await handler.handle(job)

        completed_event = next(
            msg
            for rk, msg in publisher.published_events
            if rk == VISUAL_GENERATE_COMPLETED_ROUTING_KEY
        )
        assert isinstance(completed_event, VisualGenerationCompleted)
        assert completed_event.manifest.visual_id == "vis_existing_triangle"
        assert completed_event.manifest.visual_version == 3


@pytest.mark.asyncio
class TestWorkerRuntimeVisualConsumerRegistration:
    """Verify runtime registers visual generate queue consumer and dispatches to handler."""

    async def test_runtime_registers_and_dispatches_visual_generate_message(
        self, tmp_path
    ):
        from unittest.mock import AsyncMock, patch

        from aio_pika import IncomingMessage
        from app.core.config import Settings
        from app.messaging.publisher import MessagePublisher
        from app.messaging.rabbitmq import RabbitMQConnection
        from app.schemas.stem_visual import (
            VISUAL_GENERATE_REQUESTED_ROUTING_KEY,
            VisualGenerationCompleted,
            VisualGenerationRequested,
            VisualPolicy,
        )
        from app.workers.handlers.visual_generation_handler import (
            VisualGenerationHandler,
        )
        from app.workers.runtime import WorkerRuntime

        settings = Settings(
            app_name="test_ai_services",
            rabbitmq_visual_generate_queue="ai.visual-generate.v1",
        )
        mock_conn = AsyncMock(spec=RabbitMQConnection)
        mock_conn.channel = AsyncMock()
        mock_conn.channel.is_closed = False

        store = LocalArtifactStore(base_dir=tmp_path / "artifacts")
        pipeline = StemVisualPipeline(artifact_store=store)
        publisher = MessagePublisher(mock_conn, settings.rabbitmq_event_exchange)

        published_messages: list[tuple[str, object]] = []

        async def mock_publish(routing_key: str, message: object) -> None:
            published_messages.append((routing_key, message))

        publisher.publish = AsyncMock(side_effect=mock_publish)  # type: ignore[method-assign]
        handler = VisualGenerationHandler(pipeline=pipeline, event_publisher=publisher)

        with patch("app.workers.runtime.RabbitMQConnection", return_value=mock_conn):
            runtime = WorkerRuntime(settings=settings)
            runtime.event_publisher = publisher
            runtime.register_visual_generation_handler(handler)

        snapshot = make_snapshot(
            "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC."
        )
        job_id = str(uuid4())
        job = VisualGenerationRequested(
            job_id=job_id,
            correlation_id=str(uuid4()),
            idempotency_key=f"idemp_{job_id}",
            question_snapshot=snapshot,
            visual_policy=VisualPolicy.REQUIRED,
        )

        incoming = AsyncMock(spec=IncomingMessage)
        incoming.body = job.model_dump_json(by_alias=True).encode("utf-8")
        incoming.routing_key = VISUAL_GENERATE_REQUESTED_ROUTING_KEY
        incoming.headers = {}
        incoming.content_type = "application/json"
        incoming.content_encoding = "utf-8"
        incoming.type = "VisualGenerationRequested"

        # Dispatch via the registered consumer
        consumer = runtime._visual_generate_consumer
        assert consumer is not None
        await consumer._handle_message(incoming)

        incoming.ack.assert_awaited_once()
        assert any(
            isinstance(msg, VisualGenerationCompleted) for _, msg in published_messages
        )
