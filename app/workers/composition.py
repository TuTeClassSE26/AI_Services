"""Worker composition factory for assembling exam import pipeline and runtime."""

from __future__ import annotations

import io
import logging
from collections.abc import Callable, Mapping
from typing import Any, Protocol
from uuid import uuid4

from app.clients.azure_document_client import AzureDocumentClient
from app.clients.mathpix_client import MathpixClient
from app.clients.openai_client import OpenAIClient
from app.clients.pix2tex_client import FormulaOcrResult, Pix2TexClient
from app.clients.s3_client import S3Client
from app.clients.voyage_client import VoyageClient
from app.core.config import Settings
from app.pipelines.content_processing_pipeline import ContentProcessingPipeline
from app.pipelines.essay_grading_pipeline import EssayGradingPipeline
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
from app.services.assignment_generation.pipeline import AssignmentGenerationPipeline
from app.services.content_processing.document_processor import (
    DocumentOcrClient,
    DocumentProcessor,
)
from app.services.content_processing.image_processor import (
    ImageOcrClient,
    ImageProcessor,
)
from app.services.content_processing.s3_store import ContentProcessingStore
from app.services.embedding_service import EmbeddingService
from app.services.essay_grading.knowledge_base_service import KnowledgeBaseService
from app.services.essay_grading.llm_adjudicator import LLMAdjudicator
from app.services.essay_grading.retrieval_service import HybridRetrievalService
from app.services.essay_grading.rubric_generator import RubricGeneratorService
from app.services.essay_grading.step_alignment_service import StepAlignmentService
from app.services.exam_import import DefaultPostValidator, LLMStructureResolver
from app.services.exam_import.azure_layout_extractor import AzureLayoutExtractor
from app.services.exam_import.document_normalizer import DefaultDocumentNormalizer
from app.services.exam_import.exam_document_extractor import (
    ExamImportDocumentExtractor,
)
from app.services.exam_import.formula_extractor import Pix2TexFormulaExtractor
from app.services.exam_import.gpt_batch_checkpoint import S3GptBatchCheckpoint
from app.services.exam_import.hybrid_structure_resolver import HybridStructureResolver
from app.services.exam_import.mathpix_layout_extractor import MathpixLayoutExtractor
from app.services.exam_import.mathpix_preview_generator import MathpixPreviewGenerator
from app.services.exam_import.mathpix_processor import MathpixDocumentProcessor
from app.services.exam_import.noop_formula_extractor import NoOpFormulaExtractor
from app.services.exam_import.post_validation_rules import (
    get_default_post_validation_rules,
)
from app.services.exam_import.preview_generator import PdfPreviewGenerator
from app.services.exam_import.question_editor import QuestionEditor
from app.services.exam_import.question_parser import DeterministicQuestionParser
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
from app.services.stem_visual.construction_rewriter import LlmConstructionRewriter
from app.services.stem_visual.figure_ir_extractor import (
    ChainedRewriter,
    LlmFigureDescriber,
)
from app.services.stem_visual.native_svg_renderer import NativeSvgRenderer
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.production import ProductionVisualExecutor
from app.services.stem_visual.shared_store import SharedVisualStore
from app.workers.handlers.assignment_generation_handler import (
    AssignmentGenerationHandler,
)
from app.workers.handlers.content_process_handler import ContentProcessHandler
from app.workers.handlers.document_preview_handler import DocumentPreviewHandler
from app.workers.handlers.essay_grading_handler import EssayGradingHandler
from app.workers.handlers.exam_import_handler import ExamImportHandler
from app.workers.handlers.question_edit_handler import QuestionEditHandler
from app.workers.handlers.visual_generation_handler import VisualGenerationHandler
from app.workers.runtime import WorkerRuntime

logger = logging.getLogger(__name__)


class FakeSourceLoader:
    """Fake source loader returning synthetic source document."""

    async def load(self, job: Any) -> SourceDocument:
        """Return a synthetic source for messaging tests without downloading an object."""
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
        """Return a synthetic preview without calling conversion providers."""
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
        """Return extracted content while preserving source provenance."""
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
        formula_crops_by_source_id: Mapping[str, bytes] | None = None,
    ) -> list[FormulaCandidateAssignment]:
        """Return extracted content while preserving source provenance."""
        del source, preview, extraction, formula_crops_by_source_id
        logger.info("FakeFormulaExtractor: processing formulas")
        return []


class FakeDocumentNormalizer:
    """Fake document normalizer returning normalized DocumentBlocks."""

    async def normalize(
        self,
        extraction: RawExtraction,
        formula_candidates: list[FormulaCandidateAssignment],
    ) -> list[DocumentBlock]:
        """Normalize IDs, candidates, and coordinates without dropping uncertain content."""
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
        media_crops: list[Any] | None = None,
        job_id: Any | None = None,
    ) -> list[StructuredQuestion]:
        """Resolve blocks into questions while preserving unresolved review issues."""
        del issues, media_crops, job_id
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
                answer=None,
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
        media_crops: list[Any] | None = None,
    ) -> StoredExamImportArtifacts:
        """Return synthetic artifact references without uploading objects."""
        del preview, result, media_crops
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
    resolved_normalizer = (
        normalizer if normalizer is not None else DefaultDocumentNormalizer()
    )
    structure_resolver = HybridStructureResolver(
        parser=DeterministicQuestionParser(),
        llm_resolver=LLMStructureResolver(
            client=OpenAIClient(settings),
            model_name=settings.openai_chat_model,
            allow_answer_extraction=settings.exam_import_llm_allow_answer_extraction,
            checkpoint=S3GptBatchCheckpoint(
                s3_client,
                artifact_prefix=settings.exam_import_artifact_prefix,
            ),
        ),
    )
    post_validator = DefaultPostValidator(
        rules=get_default_post_validation_rules(
            allow_answer_extraction=settings.exam_import_llm_allow_answer_extraction
        )
    )
    if settings.exam_import_ocr_provider == "azure":
        return _build_azure_exam_import_pipeline(
            settings,
            s3_client=s3_client,
            source_loader=source_loader,
            preview_generator=preview_generator,
            formula_extractor=formula_extractor,
            normalizer=resolved_normalizer,
            artifact_store=artifact_store,
            structure_resolver=structure_resolver,
            post_validator=post_validator,
        )
    return _build_mathpix_exam_import_pipeline(
        settings,
        s3_client=s3_client,
        source_loader=source_loader,
        preview_generator=preview_generator,
        formula_extractor=formula_extractor,
        normalizer=resolved_normalizer,
        artifact_store=artifact_store,
        structure_resolver=structure_resolver,
        post_validator=post_validator,
    )


def _build_mathpix_exam_import_pipeline(
    settings: Settings,
    *,
    s3_client: S3Client,
    source_loader: S3SourceLoader,
    preview_generator: PreviewGenerator | None,
    formula_extractor: FormulaExtractor | None,
    normalizer: DocumentNormalizer,
    artifact_store: ExamImportArtifactStore | None,
    structure_resolver: StructureResolver,
    post_validator: PostValidator,
) -> ExamImportPipeline:
    processor = MathpixDocumentProcessor(MathpixClient(settings))
    resolved_preview = (
        preview_generator
        if preview_generator is not None
        else MathpixPreviewGenerator(processor)
    )
    resolved_formula = (
        formula_extractor if formula_extractor is not None else NoOpFormulaExtractor()
    )
    resolved_artifact_store = artifact_store
    if resolved_artifact_store is None:
        resolved_artifact_store = S3ExamImportArtifactStore(
            s3_client,
            artifact_prefix=settings.exam_import_artifact_prefix,
            mathpix_processor=processor,
        )
    logger.info(
        "Exam import real pipeline ocr_provider=mathpix mathpix_configured=%s "
        "openai_configured=%s allow_answer_extraction=%s",
        bool(settings.mathpix_app_id and settings.mathpix_app_key),
        bool(settings.openai_api_key),
        settings.exam_import_llm_allow_answer_extraction,
    )
    return build_exam_import_pipeline(
        source_loader=source_loader,
        preview_generator=resolved_preview,
        document_extractor=MathpixLayoutExtractor(processor),
        formula_extractor=resolved_formula,
        normalizer=normalizer,
        risk_evaluator=RuleBasedRiskEvaluator(),
        structure_resolver=structure_resolver,
        post_validator=post_validator,
        artifact_store=resolved_artifact_store,
    )


def _build_azure_exam_import_pipeline(
    settings: Settings,
    *,
    s3_client: S3Client,
    source_loader: S3SourceLoader,
    preview_generator: PreviewGenerator | None,
    formula_extractor: FormulaExtractor | None,
    normalizer: DocumentNormalizer,
    artifact_store: ExamImportArtifactStore | None,
    structure_resolver: StructureResolver,
    post_validator: PostValidator,
) -> ExamImportPipeline:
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
    resolved_artifact_store = artifact_store
    if resolved_artifact_store is None:
        resolved_artifact_store = S3ExamImportArtifactStore(
            s3_client,
            artifact_prefix=settings.exam_import_artifact_prefix,
        )
    azure_client = AzureDocumentClient(settings)
    # DOCX → PDF in preview; Azure-only layout (OMML/DocxExtractor deferred).
    document_extractor = ExamImportDocumentExtractor(
        AzureLayoutExtractor(azure_client),
        docx=None,
    )
    logger.info(
        "Exam import real pipeline ocr_provider=azure azure_configured=%s "
        "openai_configured=%s pix2tex_configured=%s allow_answer_extraction=%s",
        bool(
            settings.azure_document_intelligence_endpoint
            and settings.azure_document_intelligence_api_key
        ),
        bool(settings.openai_api_key),
        pix2tex_recognizer is not None or formula_extractor is not None,
        settings.exam_import_llm_allow_answer_extraction,
    )
    return build_exam_import_pipeline(
        source_loader=source_loader,
        preview_generator=resolved_preview,
        document_extractor=document_extractor,
        formula_extractor=resolved_formula,
        normalizer=normalizer,
        risk_evaluator=RuleBasedRiskEvaluator(),
        structure_resolver=structure_resolver,
        post_validator=post_validator,
        artifact_store=resolved_artifact_store,
    )


def _load_pix2tex_recognizer() -> (
    Callable[[bytes], str | FormulaOcrResult | tuple[str, float | None]] | None
):
    """Load LatexOCR lazily on first call if installed; otherwise leave Pix2Tex unconfigured."""
    model_holder: list[Any] = []

    def recognize(image_bytes: bytes) -> FormulaOcrResult:
        if not model_holder:
            try:
                from pix2tex.cli import (
                    LatexOCR,
                )

                logger.info("Initializing Pix2Tex LatexOCR model on demand...")
                model_holder.append(LatexOCR())
                logger.info("Pix2Tex LatexOCR loaded successfully.")
            except ImportError:
                logger.warning(
                    "Pix2Tex package is not installed; formula OCR is unconfigured"
                )
                return FormulaOcrResult(latex="", confidence=None)
            except Exception:
                logger.exception("Pix2Tex LatexOCR failed to load")
                return FormulaOcrResult(latex="", confidence=None)

        model = model_holder[0]
        from PIL import Image

        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        try:
            latex, confidence = _recognize_with_confidence(model, image)
            return FormulaOcrResult(latex=latex, confidence=confidence)
        except Exception:
            logger.warning(
                "Pix2Tex confidence decode failed; falling back to default forward",
                exc_info=True,
            )
            return FormulaOcrResult(latex=str(model(image)), confidence=None)

    return recognize


def _recognize_with_confidence(ocr: Any, img: Any) -> tuple[str, float]:
    """Greedy Pix2Tex decode returning LaTeX and mean max-token probability."""
    import numpy as np
    import torch
    import torch.nn.functional as F
    from pix2tex.cli import minmax_size
    from pix2tex.dataset.transforms import (
        test_transform,
    )
    from pix2tex.utils import (
        pad,
        post_process,
        token2str,
    )

    tensor = _prepare_pix2tex_tensor(
        ocr,
        img,
        np=np,
        torch=torch,
        minmax_size=minmax_size,
        test_transform=test_transform,
        pad=pad,
    )
    with torch.no_grad():
        model = ocr.model
        decoder = model.decoder
        args = model.args
        device = tensor.device
        temperature = float(args.get("temperature", 0.25) or 0.25)

        start_tokens = torch.LongTensor([args.bos_token] * len(tensor))[:, None].to(
            device
        )
        context = model.encoder(tensor)
        eos_token = args.eos_token
        seq_len = args.max_seq_len

        was_training = decoder.net.training
        decoder.net.eval()

        out = start_tokens
        _b, t = start_tokens.shape
        mask = torch.full_like(out, True, dtype=torch.bool, device=device)
        token_probs: list[float] = []

        for _ in range(seq_len):
            x = out[:, -decoder.max_seq_len :]
            mask = mask[:, -decoder.max_seq_len :]
            logits = decoder.net(x, mask=mask, context=context)[:, -1, :]
            probs = F.softmax(logits / max(temperature, 1e-6), dim=-1)
            max_prob, sample = probs.max(dim=-1)
            token_probs.append(float(max_prob.mean().item()))
            sample = sample.unsqueeze(-1)
            out = torch.cat((out, sample), dim=-1)
            mask = F.pad(mask, (0, 1), value=True)
            if (
                eos_token is not None
                and (torch.cumsum(out == eos_token, 1)[:, -1] >= 1).all()
            ):
                break

        out = out[:, t:]
        decoder.net.train(was_training)
        conf = sum(token_probs) / len(token_probs) if token_probs else 0.0
        conf = max(0.0, min(1.0, conf))
        pred = post_process(token2str(out, ocr.tokenizer)[0])
    latex = str(pred).strip() if pred is not None else ""
    if latex.startswith("$$") and latex.endswith("$$"):
        latex = latex[2:-2].strip()
    elif latex.startswith("$") and latex.endswith("$"):
        latex = latex[1:-1].strip()
    return latex, conf


def _prepare_pix2tex_tensor(
    ocr: Any,
    img: Any,
    *,
    np: Any,
    torch: Any,
    minmax_size: Any,
    test_transform: Any,
    pad: Any,
) -> Any:
    """Replicate LatexOCR preprocessing up to the model input tensor."""
    from PIL import Image

    img = minmax_size(pad(img), ocr.args.max_dimensions, ocr.args.min_dimensions)
    if ocr.image_resizer is not None and not ocr.args.no_resize:
        with torch.no_grad():
            input_image = img.convert("RGB").copy()
            r, w, h = 1, input_image.size[0], input_image.size[1]
            t = test_transform(image=np.array(input_image))["image"][:1].unsqueeze(0)
            for _ in range(10):
                h = int(h * r)
                img = pad(
                    minmax_size(
                        input_image.resize(
                            (w, h),
                            (
                                Image.Resampling.BILINEAR
                                if r > 1
                                else Image.Resampling.LANCZOS
                            ),
                        ),
                        ocr.args.max_dimensions,
                        ocr.args.min_dimensions,
                    )
                )
                t = test_transform(image=np.array(img.convert("RGB")))["image"][
                    :1
                ].unsqueeze(0)
                w = (
                    ocr.image_resizer(t.to(ocr.args.device)).argmax(-1).item() + 1
                ) * 32
                if w == img.size[0]:
                    break
                r = w / img.size[0]
    else:
        arr = np.array(pad(img).convert("RGB"))
        t = test_transform(image=arr)["image"][:1].unsqueeze(0)
    return t.to(ocr.args.device)


def build_embedding_service(settings: Settings) -> EmbeddingService:
    """Inject the timeout-configured embedding provider into the service."""
    return EmbeddingService(client=VoyageClient(settings), settings=settings)


def build_retrieval_service(settings: Settings) -> HybridRetrievalService:
    """Compose retrieval with an explicit embedding dependency."""
    return HybridRetrievalService(
        embedding_service=build_embedding_service(settings), settings=settings
    )


def build_knowledge_base_service(settings: Settings) -> KnowledgeBaseService:
    """Compose the AI knowledge index and its embedding dependency."""
    return KnowledgeBaseService(
        embedding_service=build_embedding_service(settings), settings=settings
    )


def build_essay_grading_pipeline(
    settings: Settings,
    *,
    retrieval_service: HybridRetrievalService | None = None,
    llm_client: OpenAIClient | None = None,
    adjudicator: LLMAdjudicator | None = None,
    step_alignment_service: StepAlignmentService | None = None,
    rubric_generator: RubricGeneratorService | None = None,
) -> EssayGradingPipeline:
    """Compose the deterministic multi-tier essay grading pipeline."""
    resolved_retrieval = retrieval_service or build_retrieval_service(settings)
    resolved_llm = llm_client or OpenAIClient(settings=settings)
    resolved_adjudicator = adjudicator or LLMAdjudicator(llm_client=resolved_llm)
    resolved_alignment = step_alignment_service or StepAlignmentService(
        adjudicator=resolved_adjudicator
    )
    resolved_rubric_generator = rubric_generator or RubricGeneratorService(
        retrieval_service=resolved_retrieval,
        llm_client=resolved_llm,
    )
    return EssayGradingPipeline(
        step_alignment_service=resolved_alignment,
        retrieval_service=resolved_retrieval,
        rubric_generator=resolved_rubric_generator,
    )


def build_worker_runtime(
    settings: Settings,
    pipeline: ExamImportPipeline,
    content_pipeline: ContentProcessingPipeline | None = None,
    essay_pipeline: EssayGradingPipeline | None = None,
    question_editor: QuestionEditor | None = None,
) -> WorkerRuntime:
    """Compose the worker messaging runtime and register all domain handlers."""
    runtime = WorkerRuntime(settings)

    # 1. Register Exam Import Handler
    exam_handler = ExamImportHandler(
        pipeline=pipeline,
        event_publisher=runtime.event_publisher,
    )
    runtime.register_exam_import_handler(exam_handler)

    # 2. Register Essay Grading Handler
    resolved_essay_pipeline = essay_pipeline or build_essay_grading_pipeline(settings)
    essay_handler = EssayGradingHandler(
        pipeline=resolved_essay_pipeline,
        event_publisher=runtime.event_publisher,
        rubric_generator=resolved_essay_pipeline.rubric_generator,
    )
    runtime.register_essay_grading_handler(essay_handler)

    assignment_pipeline = build_assignment_generation_pipeline(settings)
    runtime.register_assignment_generation_handler(
        AssignmentGenerationHandler(
            pipeline=assignment_pipeline,
            event_publisher=runtime.event_publisher,
        )
    )

    visual_pipeline = StemVisualPipeline()
    visual_executor = None
    if settings.stem_visual_v2_enabled:
        visual_executor = ProductionVisualExecutor(
            SharedVisualStore(
                S3Client(settings), profile=settings.stem_visual_storage_profile
            ),
            NativeSvgRenderer(),
            renderer_version=settings.stem_visual_renderer_version,
            config_version=settings.stem_visual_config_version,
            construction_rewriter=(
                ChainedRewriter(
                    LlmConstructionRewriter(rewrite_client := OpenAIClient(settings)),
                    LlmFigureDescriber(rewrite_client),
                )
                if settings.stem_visual_llm_rewrite_enabled
                else None
            ),
        )
    runtime.register_visual_generation_handler(
        VisualGenerationHandler(
            pipeline=visual_pipeline,
            event_publisher=runtime.event_publisher,
            v2_executor=visual_executor,
        )
    )

    # 3. Register Content Process Handler
    resolved_content = content_pipeline or build_content_processing_pipeline(settings)
    runtime.register_content_process_handler(
        ContentProcessHandler(
            pipeline=resolved_content,
            event_publisher=runtime.event_publisher,
        )
    )
    editor = question_editor or QuestionEditor(
        S3Client(settings),
        OpenAIClient(settings),
        figure_model=settings.openai_assignment_chat_model.strip() or None,
    )
    runtime.register_question_edit_handler(
        QuestionEditHandler(
            editor=editor,
            event_publisher=runtime.event_publisher,
        )
    )
    runtime.register_document_preview_handler(
        DocumentPreviewHandler(
            storage=S3Client(settings),
            preview_generator=PdfPreviewGenerator(),
        )
    )
    return runtime


def build_assignment_generation_pipeline(
    settings: Settings,
) -> AssignmentGenerationPipeline:
    """Compose assignment generation with the shared retrieval and rubric services."""
    assignment_model = (
        settings.openai_assignment_chat_model.strip() or settings.openai_chat_model
    )
    assignment_settings = settings.model_copy(
        update={"openai_chat_model": assignment_model}
    )
    retrieval_service = build_retrieval_service(settings)
    llm_client = OpenAIClient(assignment_settings)
    # Rubric drafting is lighter work: keep it on the shared chat model
    # (OPENAI_CHAT_MODEL) instead of the assignment model.
    rubric_llm_client = OpenAIClient(settings)
    return AssignmentGenerationPipeline(
        settings=assignment_settings,
        retrieval=retrieval_service,
        llm=llm_client,
        rubric_generator=RubricGeneratorService(
            retrieval_service=retrieval_service,
            llm_client=rubric_llm_client,
        ),
    )


class ContentOcrClient(ImageOcrClient, DocumentOcrClient, Protocol):
    """Combined image/document OCR dependency for content processing."""


def build_content_processing_pipeline(
    settings: Settings,
    *,
    storage: object | None = None,
    ocr: ContentOcrClient | None = None,
) -> ContentProcessingPipeline:
    """Compose the content-processing pipeline with injected storage and OCR.

    Args:
        settings: Application settings (prefix, concurrency, crop padding).
        storage: Optional object-storage double for tests. Defaults to S3Client.
        ocr: Optional Mathpix double exposing ``process_image`` and
            ``process_document_content``. Defaults to MathpixClient.
    """
    resolved_storage = storage if storage is not None else S3Client(settings)
    resolved_ocr = ocr if ocr is not None else MathpixClient(settings)
    store = ContentProcessingStore(
        resolved_storage,  # type: ignore[arg-type]
        bucket=settings.aws_s3_bucket,
        artifact_prefix=settings.content_processing_artifact_prefix,
    )
    return ContentProcessingPipeline(
        store=store,
        image_processor=ImageProcessor(
            resolved_ocr,
            store.save_crop,
            padding_px=settings.content_processing_crop_padding_px,
        ),
        document_processor=DocumentProcessor(resolved_ocr, store.save_figure),
        max_concurrency=settings.content_processing_max_concurrency,
        bucket=settings.aws_s3_bucket,
    )
