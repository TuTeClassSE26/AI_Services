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
from app.services.exam_import.document_normalizer import DefaultDocumentNormalizer
from app.services.exam_import.exam_document_extractor import (
    ExamImportDocumentExtractor,
)
from app.services.exam_import.formula_extractor import Pix2TexFormulaExtractor
from app.services.exam_import.hybrid_structure_resolver import HybridStructureResolver
from app.services.exam_import.mathpix_layout_extractor import MathpixLayoutExtractor
from app.services.exam_import.mathpix_preview_generator import MathpixPreviewGenerator
from app.services.exam_import.noop_formula_extractor import NoOpFormulaExtractor
from app.services.exam_import.preview_generator import PdfPreviewGenerator
from app.services.exam_import.s3_artifact_store import S3ExamImportArtifactStore
from app.workers.composition import (
    FakeArtifactStore,
    FakeDocumentNormalizer,
    FakeFormulaExtractor,
    FakePreviewGenerator,
    build_configured_exam_import_pipeline,
    build_exam_import_pipeline,
    build_fake_exam_import_pipeline,
    build_real_exam_import_pipeline,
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


def test_build_real_exam_import_pipeline_requires_settings_only() -> None:
    settings = Settings(
        _env_file=None,
        openai_api_key="sk-test-fake-key",
        azure_document_intelligence_endpoint="https://example.cognitiveservices.azure.com/",
        azure_document_intelligence_api_key="fake-azure-key",
    )

    pipeline = build_real_exam_import_pipeline(settings)

    assert isinstance(pipeline, ExamImportPipeline)
    assert isinstance(pipeline._document_extractor, MathpixLayoutExtractor)
    assert isinstance(pipeline._preview_generator, MathpixPreviewGenerator)
    assert isinstance(pipeline._formula_extractor, NoOpFormulaExtractor)
    assert isinstance(pipeline._structure_resolver, HybridStructureResolver)


def test_build_configured_exam_import_pipeline_uses_fake_mode() -> None:
    settings = Settings(
        app_name="test-ai-service",
        rabbitmq_url="amqp://guest:guest@localhost:5672/",
        exam_import_pipeline_mode="fake",
    )

    pipeline = build_configured_exam_import_pipeline(settings)

    assert isinstance(pipeline, ExamImportPipeline)


def test_build_configured_exam_import_pipeline_real_mode_wires_real_adapters() -> None:
    settings = Settings(
        _env_file=None,
        openai_api_key="sk-test-fake-key",
        azure_document_intelligence_endpoint="https://example.cognitiveservices.azure.com/",
        azure_document_intelligence_api_key="fake-azure-key",
        exam_import_pipeline_mode="real",
    )

    pipeline = build_configured_exam_import_pipeline(settings)

    assert isinstance(pipeline._document_extractor, MathpixLayoutExtractor)
    assert isinstance(pipeline._preview_generator, MathpixPreviewGenerator)
    assert isinstance(pipeline._formula_extractor, NoOpFormulaExtractor)
    assert isinstance(pipeline._normalizer, DefaultDocumentNormalizer)
    assert isinstance(pipeline._artifact_store, S3ExamImportArtifactStore)
    assert isinstance(pipeline._structure_resolver, HybridStructureResolver)


def test_build_configured_exam_import_pipeline_azure_provider_wires_legacy_adapters() -> (
    None
):
    settings = Settings(
        _env_file=None,
        openai_api_key="sk-test-fake-key",
        azure_document_intelligence_endpoint="https://example.cognitiveservices.azure.com/",
        azure_document_intelligence_api_key="fake-azure-key",
        exam_import_pipeline_mode="real",
        exam_import_ocr_provider="azure",
    )

    pipeline = build_configured_exam_import_pipeline(settings)

    assert isinstance(pipeline._document_extractor, ExamImportDocumentExtractor)
    assert isinstance(pipeline._preview_generator, PdfPreviewGenerator)
    assert isinstance(pipeline._formula_extractor, Pix2TexFormulaExtractor)


def test_build_real_exam_import_pipeline_instantiates_with_explicit_adapters() -> None:
    settings = Settings(
        app_name="test-ai-service",
        rabbitmq_url="amqp://guest:guest@localhost:5672/",
        openai_api_key="sk-test-fake-key",
        azure_document_intelligence_endpoint="https://example.cognitiveservices.azure.com/",
        azure_document_intelligence_api_key="fake-azure-key",
    )
    preview_generator = FakePreviewGenerator()
    formula_extractor = FakeFormulaExtractor()
    normalizer = FakeDocumentNormalizer()
    artifact_store = FakeArtifactStore()

    pipeline = build_real_exam_import_pipeline(
        settings,
        preview_generator=preview_generator,
        formula_extractor=formula_extractor,
        normalizer=normalizer,
        artifact_store=artifact_store,
    )

    assert isinstance(pipeline, ExamImportPipeline)
    assert pipeline._preview_generator is preview_generator
    assert pipeline._formula_extractor is formula_extractor
    assert pipeline._normalizer is normalizer
    assert pipeline._artifact_store is artifact_store


def test_build_real_pipeline_composes_default_artifact_store_with_shared_client() -> (
    None
):
    settings = Settings(
        _env_file=None,
        openai_api_key="sk-test-fake-key",
        azure_document_intelligence_endpoint="https://example.cognitiveservices.azure.com/",
        azure_document_intelligence_api_key="fake-azure-key",
        exam_import_artifact_prefix="exam-import-stage",
    )

    pipeline = build_real_exam_import_pipeline(
        settings,
        preview_generator=FakePreviewGenerator(),
        formula_extractor=FakeFormulaExtractor(),
        normalizer=FakeDocumentNormalizer(),
    )

    assert isinstance(pipeline._artifact_store, S3ExamImportArtifactStore)
    assert pipeline._artifact_store._uploader is pipeline._source_loader._s3_client
    assert pipeline._artifact_store._artifact_prefix == "exam-import-stage"


def test_build_worker_runtime_registers_handler() -> None:
    settings = Settings(
        app_name="test-ai-service",
        rabbitmq_url="amqp://guest:guest@localhost:5672/",
    )
    runtime = build_worker_runtime(settings, build_fake_exam_import_pipeline())
    assert runtime is not None
    assert runtime.event_publisher is not None
    assert "question.edit.requested.v1" in runtime._question_edit_consumer._handlers


def test_build_exam_import_pipeline_requires_explicit_adapters() -> None:
    with pytest.raises(TypeError):
        build_exam_import_pipeline()  # type: ignore[call-arg]
