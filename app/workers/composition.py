"""Worker composition factory for assembling exam import pipeline and runtime."""

from __future__ import annotations

import io
import logging
from collections.abc import Callable
from typing import Any
from uuid import uuid4

from app.clients.azure_document_client import AzureDocumentClient
from app.clients.openai_client import OpenAIClient
from app.clients.pix2tex_client import Pix2TexClient
from app.clients.s3_client import S3Client
from app.core.config import Settings
from app.pipelines.exam_import_pipeline import ExamImportPipeline
from app.schemas.exam_imports import (
    BlockType,
    Candidate,
    CandidateSource,
    DocumentBlock,
    ObjectStorageReference,
    QuestionChoice,
    ReviewIssue,
    SourceDocumentType,
    StructuredQuestion,
)
from app.services.exam_import import DefaultPostValidator, LLMStructureResolver
from app.services.exam_import.azure_layout_extractor import AzureLayoutExtractor
from app.services.exam_import.document_normalizer import DefaultDocumentNormalizer
from app.services.exam_import.docx_extractor import DocxExtractor
from app.services.exam_import.exam_document_extractor import (
    ExamImportDocumentExtractor,
)
from app.services.exam_import.formula_extractor import Pix2TexFormulaExtractor
from app.services.exam_import.preview_generator import PdfPreviewGenerator
from app.services.exam_import.rule_based_risk_evaluator import RuleBasedRiskEvaluator
from app.services.exam_import.s3_artifact_store import S3ExamImportArtifactStore
from app.services.exam_import.s3_source_loader import S3SourceLoader
from app.services.exam_import_stages import (
    DocumentExtractor,
    DocumentNormalizer,
    ExamImportArtifactStore,
    ExamSourceLoader,
    ExtractedBlock,
    FormulaCandidateAssignment,
    FormulaExtractor,
    PostValidator,
    PreviewDocument,
    PreviewGenerator,
    RawExtraction,
    RiskEvaluator,
    SourceDocument,
    StoredExamImportArtifacts,
    StructureResolver,
)
from app.workers.handlers.exam_import_handler import ExamImportHandler
from app.workers.runtime import WorkerRuntime

logger = logging.getLogger(__name__)


class FakeSourceLoader:
    """Fake source loader returning synthetic source document."""

    async def load(self, job: Any) -> SourceDocument:
        logger.info(
            "FakeSourceLoader: loading document for job=%s",
            getattr(job, "job_id", "unknown"),
        )
        return SourceDocument(
            content=b"%PDF-1.4 Fake PDF Content",
            source_type=getattr(job, "source_type", SourceDocumentType.PDF),
            file_name=getattr(job, "original_file_name", "test_exam.pdf"),
        )


class FakePreviewGenerator:
    """Fake preview generator returning synthetic preview document."""

    async def generate(self, source: SourceDocument) -> PreviewDocument:
        logger.info(
            "FakePreviewGenerator: generating preview for file=%s", source.file_name
        )
        return PreviewDocument(
            pdf_content=b"%PDF-1.4 Fake Preview",
            page_count=1,
            page_images=(b"\x89PNG\r\n\x1a\nFakeImage",),
        )


class FakeDocumentExtractor:
    """Fake document extractor returning initial extracted blocks."""

    async def extract(
        self,
        source: SourceDocument,
        preview: PreviewDocument,
    ) -> RawExtraction:
        del source, preview
        logger.info("FakeDocumentExtractor: extracting blocks from source")
        return RawExtraction(
            blocks=(
                ExtractedBlock(
                    source_id="ext-1",
                    page_number=1,
                    kind=BlockType.TEXT,
                    text="Câu 1: Cho hàm số y = f(x). Giá trị cực đại bằng:",
                    candidate=Candidate(
                        source=CandidateSource.AZURE,
                        value="Câu 1: Cho hàm số y = f(x). Giá trị cực đại bằng:",
                        confidence=0.95,
                    ),
                ),
            )
        )


class FakeFormulaExtractor:
    """Fake formula extractor returning formula candidates."""

    async def extract(
        self,
        source: SourceDocument,
        preview: PreviewDocument,
        extraction: RawExtraction,
    ) -> list[FormulaCandidateAssignment]:
        del source, preview, extraction
        logger.info("FakeFormulaExtractor: processing formulas")
        return []


class FakeDocumentNormalizer:
    """Fake document normalizer returning normalized DocumentBlocks."""

    async def normalize(
        self,
        extraction: RawExtraction,
        formula_candidates: list[FormulaCandidateAssignment],
    ) -> list[DocumentBlock]:
        del formula_candidates
        logger.info(
            "FakeDocumentNormalizer: normalizing %d blocks", len(extraction.blocks)
        )
        block_id = uuid4()
        return [
            DocumentBlock(
                block_id=block_id,
                page_number=1,
                block_type=BlockType.TEXT,
                text="Câu 1: Cho hàm số y = f(x). Giá trị cực đại bằng:",
                candidates=[
                    Candidate(
                        source=CandidateSource.AZURE,
                        value="Câu 1: Cho hàm số y = f(x). Giá trị cực đại bằng:",
                        confidence=0.95,
                    )
                ],
            )
        ]


class FakeStructureResolver:
    """Fake structure resolver returning structured questions."""

    async def resolve(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
    ) -> list[StructuredQuestion]:
        del issues
        logger.info(
            "FakeStructureResolver: resolving structure for %d blocks", len(blocks)
        )
        block_ids = [block.block_id for block in blocks]
        return [
            StructuredQuestion(
                sequence=1,
                stem="Cho hàm số y = f(x). Giá trị cực đại bằng:",
                choices=[
                    QuestionChoice(label="A", content="2", source_block_ids=block_ids),
                    QuestionChoice(label="B", content="3", source_block_ids=block_ids),
                    QuestionChoice(label="C", content="4", source_block_ids=block_ids),
                    QuestionChoice(label="D", content="5", source_block_ids=block_ids),
                ],
                answer="A",
                source_block_ids=block_ids,
            )
        ]


class FakeArtifactStore:
    """Fake artifact store returning synthetic storage references."""

    async def save(
        self,
        job: Any,
        preview: PreviewDocument,
        result: Any,
    ) -> StoredExamImportArtifacts:
        del preview, result
        job_id = getattr(job, "job_id", "test-job")
        logger.info("FakeArtifactStore: saving artifacts for job=%s", job_id)
        return StoredExamImportArtifacts(
            result=ObjectStorageReference(key=f"imports/{job_id}/result.json"),
            preview=ObjectStorageReference(key=f"imports/{job_id}/preview.pdf"),
        )


def build_exam_import_pipeline(
    source_loader: ExamSourceLoader,
    preview_generator: PreviewGenerator,
    document_extractor: DocumentExtractor,
    formula_extractor: FormulaExtractor,
    normalizer: DocumentNormalizer,
    risk_evaluator: RiskEvaluator,
    structure_resolver: StructureResolver,
    post_validator: PostValidator,
    artifact_store: ExamImportArtifactStore,
) -> ExamImportPipeline:
    """Compose an ExamImportPipeline instance from explicit stage adapters."""
    return ExamImportPipeline(
        source_loader=source_loader,
        preview_generator=preview_generator,
        document_extractor=document_extractor,
        formula_extractor=formula_extractor,
        normalizer=normalizer,
        risk_evaluator=risk_evaluator,
        structure_resolver=structure_resolver,
        post_validator=post_validator,
        artifact_store=artifact_store,
    )


def build_fake_exam_import_pipeline() -> ExamImportPipeline:
    """Compose the offline skeleton pipeline using fake adapters."""
    return build_exam_import_pipeline(
        source_loader=FakeSourceLoader(),
        preview_generator=FakePreviewGenerator(),
        document_extractor=FakeDocumentExtractor(),
        formula_extractor=FakeFormulaExtractor(),
        normalizer=FakeDocumentNormalizer(),
        risk_evaluator=RuleBasedRiskEvaluator(),
        structure_resolver=FakeStructureResolver(),
        post_validator=DefaultPostValidator(),
        artifact_store=FakeArtifactStore(),
    )


def build_configured_exam_import_pipeline(settings: Settings) -> ExamImportPipeline:
    """Compose the exam import pipeline selected by application settings."""
    if settings.exam_import_pipeline_mode == "fake":
        logger.warning(
            "Exam import worker is using fake pipeline adapters; "
            "do not use this mode for real jobs."
        )
        return build_fake_exam_import_pipeline()
    return build_real_exam_import_pipeline(settings)


def build_real_exam_import_pipeline(
    settings: Settings,
    *,
    preview_generator: PreviewGenerator | None = None,
    formula_extractor: FormulaExtractor | None = None,
    normalizer: DocumentNormalizer | None = None,
    artifact_store: ExamImportArtifactStore | None = None,
) -> ExamImportPipeline:
    """Compose an ExamImportPipeline using real Huy/Kiệt/Lâm adapters."""
    s3_client = S3Client(settings)
    source_loader = S3SourceLoader(s3_client)
    resolved_preview = (
        preview_generator if preview_generator is not None else PdfPreviewGenerator()
    )
    pix2tex_recognizer = (
        None if formula_extractor is not None else _load_pix2tex_recognizer()
    )
    resolved_formula = (
        formula_extractor
        if formula_extractor is not None
        else Pix2TexFormulaExtractor(Pix2TexClient(recognizer=pix2tex_recognizer))
    )
    resolved_normalizer = (
        normalizer if normalizer is not None else DefaultDocumentNormalizer()
    )
    resolved_artifact_store = artifact_store
    if resolved_artifact_store is None:
        resolved_artifact_store = S3ExamImportArtifactStore(
            s3_client,
            artifact_prefix=settings.exam_import_artifact_prefix,
        )
    azure_client = AzureDocumentClient(settings)
    document_extractor = ExamImportDocumentExtractor(
        AzureLayoutExtractor(azure_client),
        DocxExtractor(),
    )
    structure_resolver = LLMStructureResolver(
        client=OpenAIClient(settings),
        model_name=settings.openai_chat_model,
    )
    logger.info(
        "Exam import real pipeline azure_configured=%s openai_configured=%s "
        "pix2tex_configured=%s",
        bool(
            settings.azure_document_intelligence_endpoint
            and settings.azure_document_intelligence_api_key
        ),
        bool(settings.openai_api_key),
        pix2tex_recognizer is not None or formula_extractor is not None,
    )
    return build_exam_import_pipeline(
        source_loader=source_loader,
        preview_generator=resolved_preview,
        document_extractor=document_extractor,
        formula_extractor=resolved_formula,
        normalizer=resolved_normalizer,
        risk_evaluator=RuleBasedRiskEvaluator(),
        structure_resolver=structure_resolver,
        post_validator=DefaultPostValidator(),
        artifact_store=resolved_artifact_store,
    )


def _load_pix2tex_recognizer() -> Callable[[bytes], str] | None:
    """Load LatexOCR if installed; otherwise leave Pix2Tex unconfigured."""
    try:
        from pix2tex.cli import LatexOCR

        model = LatexOCR()
    except ImportError:
        logger.warning("Pix2Tex package is not installed; formula OCR is unconfigured")
        return None
    except Exception:
        logger.exception("Pix2Tex LatexOCR failed to load")
        return None

    logger.info("Pix2Tex LatexOCR loaded")

    def recognize(image_bytes: bytes) -> str:
        from PIL import Image

        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        return str(model(image))

    return recognize


def build_worker_runtime(
    settings: Settings,
    pipeline: ExamImportPipeline,
) -> WorkerRuntime:
    """Compose the worker messaging runtime and register the exam import handler."""
    runtime = WorkerRuntime(settings)
    handler = ExamImportHandler(
        pipeline=pipeline,
        event_publisher=runtime.event_publisher,
    )
    runtime.register_exam_import_handler(handler)
    return runtime
