"""Cross-boundary mapping and worker rejection tests for Backend visual bindings."""

import hashlib
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.schemas.assignment_generation import GeneratedMcq
from app.schemas.stem_visual import (
    ArtifactRef,
    SourceVisualIdentity,
    VisualGenerationCompleted,
    VisualGenerationRequested,
)
from app.services.stem_visual.artifact_store import LocalArtifactStore
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.snapshot_adapter import (
    compute_canonical_snapshot_hash,
    map_generated_questions_to_snapshots,
)
from app.workers.handlers.visual_generation_handler import VisualGenerationHandler
from pydantic import ValidationError


def questions():
    return [
        GeneratedMcq(
            sequence=sequence,
            stem="Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC.",
            difficulty="easy",
            score=1,
            verification_status="passed",
            choices=[
                {"label": "A", "content": "5 cm"},
                {"label": "B", "content": "6 cm"},
            ],
            correct_labels=["A"],
            solution="BC = 5 cm",
        )
        for sequence in (7, 2)
    ]


def make_job():
    assignment_id = str(uuid4())
    mapping = {7: (str(uuid4()), 4), 2: (str(uuid4()), 1)}
    snapshot = map_generated_questions_to_snapshots(
        questions(), assignment_id, mapping
    )[0]
    return VisualGenerationRequested(
        schema_version=2,
        operation_id=uuid4(),
        assignment_job_id=assignment_id,
        source_sequence=7,
        question_id=mapping[7][0],
        question_version=4,
        question_snapshot_hash=snapshot.snapshot_hash,
        snapshot_hash_profile="python-json-v1",
        visual_id=str(uuid4()),
        visual_version=9,
        idempotency_key="operation-test",
        question_snapshot=snapshot,
        visual_policy="required",
        deadline_at=datetime.now(UTC) + timedelta(minutes=5),
    )


def test_mapper_uses_source_sequence_not_position():
    mapping = {2: ("second", 3), 7: ("first", 8)}
    snapshots = map_generated_questions_to_snapshots(questions(), "assignment", mapping)
    assert [
        (s.sequence, s.backend_question_id, s.question_version) for s in snapshots
    ] == [
        (7, "first", 8),
        (2, "second", 3),
    ]
    assert all(s.snapshot_hash == compute_canonical_snapshot_hash(s) for s in snapshots)


@pytest.mark.parametrize(
    "mapping",
    [{7: ("a", 1)}, {7: ("a", 1), 2: ("a", 2)}, {7: ("a", True), 2: ("b", 2)}],
)
def test_mapper_rejects_missing_duplicate_or_invalid_bindings(mapping):
    with pytest.raises(ValueError):
        map_generated_questions_to_snapshots(questions(), "assignment", mapping)


def test_mapper_rejects_duplicate_source_sequence():
    item = questions()[0]
    with pytest.raises(ValueError, match="Duplicate"):
        map_generated_questions_to_snapshots([item, item], "assignment", {7: ("a", 1)})


def test_v2_requires_explicit_binding_and_roundtrips():
    job = make_job()
    assert VisualGenerationRequested.model_validate_json(job.model_dump_json()) == job
    payload = job.model_dump()
    del payload["visualVersion"]
    with pytest.raises(ValidationError):
        VisualGenerationRequested.model_validate(payload)
    payload["visualVersion"] = 9
    del payload["questionId"]
    with pytest.raises(ValidationError):
        VisualGenerationRequested.model_validate(payload)


@pytest.mark.asyncio
async def test_worker_preserves_reserved_identity_on_completed(tmp_path):
    job = make_job()
    job = job.model_copy(
        update={
            "source_visual": SourceVisualIdentity(
                source_visual_id=job.visual_id,
                source_visual_version=2,
            )
        }
    )
    publisher = AsyncMock()
    handler = VisualGenerationHandler(
        StemVisualPipeline(artifact_store=LocalArtifactStore(tmp_path)),
        publisher,
    )
    await handler.handle(job)
    event = publisher.publish.call_args.args[1]
    assert isinstance(event, VisualGenerationCompleted)
    assert event.manifest.question_id == str(job.question_id)
    assert event.manifest.visual_version == 9
    assert event.visual_id == job.visual_id
    assert event.source_sequence == 7
    assert event.question_snapshot_hash == job.question_snapshot_hash
    assert (
        VisualGenerationCompleted.model_validate_json(event.model_dump_json()) == event
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "field,value",
    [
        ("source_sequence", 2),
        ("question_version", 5),
        ("question_id", uuid4()),
        ("question_snapshot_hash", "a" * 64),
        ("assignment_job_id", uuid4()),
    ],
)
async def test_worker_blocks_mismatched_snapshot_before_pipeline(field, value):
    job = make_job().model_copy(update={field: value})
    pipeline, publisher = AsyncMock(), AsyncMock()
    await VisualGenerationHandler(pipeline, publisher).handle(job)
    pipeline.run_full_pipeline.assert_not_awaited()
    event = publisher.publish.call_args.args[1]
    assert event.detail_code == "QUESTION_BINDING_MISMATCH"
    assert getattr(event, field) == value
    assert event.operation_id == job.operation_id
    assert event.necessity == "required"


@pytest.mark.asyncio
async def test_artifact_loader_verifies_bytes_and_maps_success(tmp_path):
    job = make_job()
    raw = job.question_snapshot.model_dump_json().encode()
    job = job.model_copy(
        update={
            "question_snapshot": None,
            "snapshot_artifact_ref": ArtifactRef(
                object_key="authorized/snapshot.json",
                mime_type="application/json",
                checksum_sha256=hashlib.sha256(raw).hexdigest(),
            ),
        }
    )
    loader = AsyncMock(return_value=raw)
    publisher = AsyncMock()
    handler = VisualGenerationHandler(
        StemVisualPipeline(artifact_store=LocalArtifactStore(tmp_path)),
        publisher,
        loader,
    )
    await handler.handle(job)
    assert isinstance(publisher.publish.call_args.args[1], VisualGenerationCompleted)
    loader.return_value = raw + b" "
    await handler.handle(job)
    assert (
        publisher.publish.call_args.args[1].detail_code
        == "SNAPSHOT_BYTES_CHECKSUM_MISMATCH"
    )


@pytest.mark.asyncio
async def test_unconfigured_resolver_and_transport_failure_keep_expected_binding():
    job = make_job().model_copy(
        update={
            "question_snapshot": None,
            "snapshot_artifact_ref": ArtifactRef(
                object_key="arbitrary/local/path",
                mime_type="application/json",
                checksum_sha256="a" * 64,
            ),
        }
    )
    pipeline, publisher = AsyncMock(), AsyncMock()
    handler = VisualGenerationHandler(pipeline, publisher)
    await handler.handle(job)
    assert (
        publisher.publish.call_args.args[1].detail_code
        == "SNAPSHOT_RESOLVER_NOT_CONFIGURED"
    )
    await handler.handle_terminal_failure(job, RuntimeError("private text"))
    event = publisher.publish.call_args.args[1]
    assert event.question_id == job.question_id
    assert event.visual_version == 9
    assert "private text" not in event.model_dump_json()
    pipeline.run_full_pipeline.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change,code",
    [
        (
            {"snapshot_hash_profile": "unagreed-profile"},
            "UNSUPPORTED_SNAPSHOT_HASH_PROFILE",
        ),
        (
            {"deadline_at": datetime.now(UTC) - timedelta(minutes=5)},
            "OPERATION_DEADLINE_EXCEEDED",
        ),
    ],
)
async def test_profile_and_deadline_fail_closed(change, code):
    job = make_job().model_copy(update=change)
    pipeline, publisher = AsyncMock(), AsyncMock()
    handler = VisualGenerationHandler(pipeline, publisher)
    await handler.handle(job)
    first = publisher.publish.call_args.args[1]
    await handler.handle(job)
    second = publisher.publish.call_args.args[1]
    assert first.detail_code == code
    assert first.message_id == second.message_id
    pipeline.run_full_pipeline.assert_not_awaited()


def test_legacy_request_does_not_emit_new_binding_fields():
    snapshot = make_job().question_snapshot
    job = VisualGenerationRequested(
        idempotency_key="legacy", question_snapshot=snapshot
    )
    data = job.model_dump()
    assert data["schemaVersion"] == 1
    assert (
        not {"questionId", "visualVersion", "operationId", "deadlineAt", "visualId"}
        & data.keys()
    )
