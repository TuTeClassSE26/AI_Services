"""Unit tests for worker composition and fake adapter pipeline execution."""

from uuid import uuid4

import pytest
from app.core.config import Settings
from app.pipelines.exam_import_pipeline import ExamImportPipeline
from app.schemas.exam_imports import (
    ExamImportRequested,
    ObjectStorageReference,
    SourceDocumentType,
)
from app.workers.composition import (
    build_exam_import_pipeline,
    build_fake_exam_import_pipeline,
    build_worker_runtime,
)


@pytest.mark.asyncio
async def test_build_exam_import_pipeline_executes_with_fake_adapters() -> None:
    pipeline = build_fake_exam_import_pipeline()
    assert isinstance(pipeline, ExamImportPipeline)

    job = ExamImportRequested(
        document_id=uuid4(),
        tenant_id=uuid4(),
        source=ObjectStorageReference(key="imports/job-123/original.pdf"),
        source_type=SourceDocumentType.PDF,
        original_file_name="sample.pdf",
    )

    progress_events = []

    async def on_progress(stage, percent):
        progress_events.append((stage, percent))

    outcome = await pipeline.run(job, on_progress=on_progress)

    assert outcome.result.document_id == job.document_id
    assert len(outcome.result.questions) == 1
    assert outcome.result.questions[0].sequence == 1
    assert outcome.artifacts.result.key == f"imports/{job.job_id}/result.json"
    assert outcome.artifacts.preview.key == f"imports/{job.job_id}/preview.pdf"
    assert len(progress_events) == 9


def test_build_worker_runtime_registers_handler() -> None:
    settings = Settings(
        app_name="test-ai-service",
        rabbitmq_url="amqp://guest:guest@localhost:5672/",
    )
    runtime = build_worker_runtime(settings, build_fake_exam_import_pipeline())
    assert runtime is not None
    assert runtime.event_publisher is not None


def test_build_exam_import_pipeline_requires_explicit_adapters() -> None:
    with pytest.raises(TypeError):
        build_exam_import_pipeline()  # type: ignore[call-arg]
