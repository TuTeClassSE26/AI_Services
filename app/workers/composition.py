"""Worker composition factory for assembling exam import pipeline and runtime."""

import importlib
import inspect
import logging
from typing import Any
from uuid import uuid4

from app.clients.azure_document_client import AzureDocumentClient
from app.clients.openai_client import OpenAIClient
from app.clients.s3_client import S3Client
from app.core.config import Settings
from app.core.exceptions import PermanentJobError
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
from app.services.exam_import.rule_based_risk_evaluator import RuleBasedRiskEvaluator
from app.services.exam_import.s3_artifact_store import S3ArtifactStore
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


# --- Fake / Stub Adapters for Skeleton & Offline Testing ---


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
        logger.info("FakeFormulaExtractor: processing formulas")
        return []


class FakeDocumentNormalizer:
    """Fake document normalizer returning normalized DocumentBlocks."""

    async def normalize(
        self,
        extraction: RawExtraction,
        formula_candidates: list[FormulaCandidateAssignment],
    ) -> list[DocumentBlock]:
        logger.info(
            "FakeDocumentNormalizer: normalizing %d blocks", len(extraction.blocks)
        )
        b_id = uuid4()
        return [
            DocumentBlock(
                block_id=b_id,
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
        logger.info(
            "FakeStructureResolver: resolving structure for %d blocks", len(blocks)
        )
        block_ids = [b.block_id for b in blocks]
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
        job_id = getattr(job, "job_id", "test-job")
        logger.info("FakeArtifactStore: saving artifacts for job=%s", job_id)
        return StoredExamImportArtifacts(
            result=ObjectStorageReference(key=f"imports/{job_id}/result.json"),
            preview=ObjectStorageReference(key=f"imports/{job_id}/preview.pdf"),
        )


# --- Pipeline & Runtime Composition Builders ---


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
    """Compose an ExamImportPipeline instance from explicit stage adapters.

    Args:
        source_loader: Source loader adapter.
        preview_generator: Preview generator adapter.
        document_extractor: Document extractor adapter.
        formula_extractor: Formula extractor adapter.
        normalizer: Document normalizer adapter.
        risk_evaluator: Risk evaluator adapter.
        structure_resolver: Structure resolver adapter.
        post_validator: Post validator adapter.
        artifact_store: Artifact store adapter.

    Returns:
        Fully configured ExamImportPipeline instance.
    """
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
    """Compose the offline task-3 skeleton pipeline using fake adapters."""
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
            "Exam import worker is using fake pipeline adapters; do not use this mode for real jobs."
        )
        return build_fake_exam_import_pipeline()

    adapters = _load_real_cross_owner_adapters(settings)
    return build_real_exam_import_pipeline(settings, **adapters)


def build_real_exam_import_pipeline(
    settings: Settings,
    *,
    preview_generator: PreviewGenerator | None = None,
    formula_extractor: FormulaExtractor | None = None,
    normalizer: DocumentNormalizer | None = None,
    artifact_store: ExamImportArtifactStore | None = None,
) -> ExamImportPipeline:
    """Compose an ExamImportPipeline instance using configured provider adapters.

    Args:
        settings: Application settings containing AWS, Azure, and OpenAI credentials.
        preview_generator: Huy-owned preview adapter.
        formula_extractor: Kiệt-owned formula adapter.
        normalizer: Kiệt-owned normalizer adapter.
        artifact_store: Optional artifact-store override. By default, composition
            injects the same S3 client used by the source loader.

    Returns:
        Configured ExamImportPipeline with real adapters only.
    """
    _require_cross_owner_adapter(preview_generator, "preview_generator")
    _require_cross_owner_adapter(formula_extractor, "formula_extractor")
    _require_cross_owner_adapter(normalizer, "normalizer")
    s3_client = S3Client(settings)
    source_loader = S3SourceLoader(s3_client)
    resolved_artifact_store = artifact_store
    if resolved_artifact_store is None:
        resolved_artifact_store = S3ArtifactStore(
            s3_client,
            artifact_prefix=settings.exam_import_artifact_prefix,
        )

    azure_client = AzureDocumentClient(settings)
    document_extractor = AzureLayoutExtractor(azure_client)

    llm_client = OpenAIClient(settings)
    structure_resolver = LLMStructureResolver(
        client=llm_client,
        model_name=settings.openai_chat_model,
    )

    risk_evaluator = RuleBasedRiskEvaluator()
    post_validator = DefaultPostValidator()

    return build_exam_import_pipeline(
        source_loader=source_loader,
        preview_generator=preview_generator,
        document_extractor=document_extractor,
        formula_extractor=formula_extractor,
        normalizer=normalizer,
        risk_evaluator=risk_evaluator,
        structure_resolver=structure_resolver,
        post_validator=post_validator,
        artifact_store=resolved_artifact_store,
    )


def _require_cross_owner_adapter(adapter: object | None, name: str) -> None:
    if adapter is None:
        raise PermanentJobError(
            f"Cannot build real exam import worker without {name}; "
            "this adapter is owned by Huy/Kiệt and must be composed after their task output is merged."
        )


def _load_real_cross_owner_adapters(
    settings: Settings,
) -> dict[
    str,
    PreviewGenerator | FormulaExtractor | DocumentNormalizer,
]:
    return {
        "preview_generator": _instantiate_adapter(
            "app.services.exam_import.libreoffice_preview_generator",
            "LibreOfficePreviewGenerator",
            settings,
        ),
        "formula_extractor": _instantiate_adapter(
            "app.services.exam_import.pix2tex_formula_extractor",
            "Pix2TexFormulaExtractor",
            settings,
        ),
        "normalizer": _instantiate_adapter(
            "app.services.exam_import.default_document_normalizer",
            "DefaultDocumentNormalizer",
            settings,
        ),
    }


def _instantiate_adapter(
    module_name: str, class_name: str, settings: Settings
) -> object:
    try:
        module = importlib.import_module(module_name)
        adapter_class = getattr(module, class_name)
    except (ImportError, AttributeError) as exc:
        raise PermanentJobError(
            f"Real exam import adapter {module_name}.{class_name} is not available. "
            "Implement the adapter or set EXAM_IMPORT_PIPELINE_MODE=fake for local scaffold runs."
        ) from exc

    signature = inspect.signature(adapter_class)
    required_parameters = [
        parameter
        for parameter in signature.parameters.values()
        if parameter.default is inspect.Parameter.empty
        and parameter.kind
        in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    if required_parameters:
        return adapter_class(settings)
    return adapter_class()


def build_worker_runtime(
    settings: Settings,
    pipeline: ExamImportPipeline,
) -> WorkerRuntime:
    """Compose the complete worker messaging runtime and register the exam import handler.

    Args:
        settings: Application settings.
        pipeline: Preconfigured ExamImportPipeline using real provider adapters.

    Returns:
        Configured WorkerRuntime instance ready to start.
    """
    runtime = WorkerRuntime(settings)
    handler = ExamImportHandler(
        pipeline=pipeline,
        event_publisher=runtime.event_publisher,
    )
    runtime.register_exam_import_handler(handler)
    return runtime
