"""Deterministic orchestration for importing PDF/DOCX exams (Math-like order)."""

import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from time import perf_counter
from typing import TypeVar
from uuid import UUID

from app.schemas.exam_imports import (
    ExamImportRequested,
    ExamImportResult,
    ExamImportStage,
    IssueSummary,
    ReviewIssueType,
)
from app.services.exam_import.formula_decision import annotate_formula_decisions
from app.services.exam_import.media_crop import CroppedMedia, crop_media_catalog
from app.services.exam_import.question_merge import sort_questions_by_source_order
from app.services.exam_import_stages import (
    DocumentExtractor,
    DocumentNormalizer,
    ExamImportArtifactStore,
    ExamSourceLoader,
    FormulaExtractor,
    PostValidator,
    PreviewGenerator,
    RiskEvaluator,
    StoredExamImportArtifacts,
    StructureResolver,
)

ProgressCallback = Callable[[ExamImportStage, int], Awaitable[None]]
T = TypeVar("T")
logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ExamImportPipelineResult:
    """Validated exam content and its persisted artifact references."""

    result: ExamImportResult
    artifacts: StoredExamImportArtifacts
    issue_summary: IssueSummary


class ExamImportPipeline:
    """Run stages in Math order: Azure → crop → Pix2Tex → rules → GPT → S3."""

    def __init__(
        self,
        source_loader: ExamSourceLoader,
        preview_generator: PreviewGenerator,
        document_extractor: DocumentExtractor,
        formula_extractor: FormulaExtractor,
        normalizer: DocumentNormalizer,
        risk_evaluator: RiskEvaluator,
        structure_resolver: StructureResolver,
        post_validator: PostValidator,
        artifact_store: ExamImportArtifactStore,
    ) -> None:
        self._source_loader = source_loader
        self._preview_generator = preview_generator
        self._document_extractor = document_extractor
        self._formula_extractor = formula_extractor
        self._normalizer = normalizer
        self._risk_evaluator = risk_evaluator
        self._structure_resolver = structure_resolver
        self._post_validator = post_validator
        self._artifact_store = artifact_store

    async def run(
        self,
        job: ExamImportRequested,
        on_progress: ProgressCallback | None = None,
    ) -> ExamImportPipelineResult:
        """Extract, validate, and store exam artifacts while publishing progress.

        Args:
            job: Versioned command identifying the immutable source object.
            on_progress: Optional callback notified after stage transitions.

        Returns:
            Validated exam result and persisted artifact references.

        Raises:
            PermanentJobError: Source or output invariants are invalid.
            RetryableJobError: A dependency cannot complete a stage temporarily.
        """
        await self._report(on_progress, ExamImportStage.DOWNLOADING, 5)
        source = await self._run_stage(
            job,
            ExamImportStage.DOWNLOADING,
            self._source_loader.load(job),
        )

        await self._report(on_progress, ExamImportStage.GENERATING_PREVIEW, 15)
        preview = await self._run_stage(
            job,
            ExamImportStage.GENERATING_PREVIEW,
            self._preview_generator.generate(source),
        )

        # Azure on canonical PDF only (DOCX already converted in preview).
        await self._report(on_progress, ExamImportStage.EXTRACTING, 30)
        extraction = await self._run_stage(
            job,
            ExamImportStage.EXTRACTING,
            self._document_extractor.extract(source, preview),
        )

        # Normalize without Pix first so crop can use DocumentBlock bboxes.
        await self._report(on_progress, ExamImportStage.NORMALIZING, 50)
        blocks_for_crop = await self._run_stage(
            job,
            ExamImportStage.NORMALIZING,
            self._normalizer.normalize(extraction, []),
        )

        await self._report(on_progress, ExamImportStage.PROCESSING_FORMULAS, 55)
        media_crops = await self._run_stage(
            job,
            ExamImportStage.PROCESSING_FORMULAS,
            crop_media_catalog(preview.pdf_content, blocks_for_crop),
        )
        formula_crop_map = _formula_crops_by_source_id(blocks_for_crop, media_crops)

        formula_candidates = await self._run_stage(
            job,
            ExamImportStage.PROCESSING_FORMULAS,
            self._formula_extractor.extract(
                source,
                preview,
                extraction,
                formula_crops_by_source_id=formula_crop_map,
            ),
        )

        blocks = await self._run_stage(
            job,
            ExamImportStage.NORMALIZING,
            self._normalizer.normalize(extraction, formula_candidates),
        )
        _reapply_crop_filenames(blocks, media_crops)
        blocks = annotate_formula_decisions(blocks)

        await self._report(on_progress, ExamImportStage.EVALUATING_RISK, 65)
        pre_validation_issues = await self._run_stage(
            job,
            ExamImportStage.EVALUATING_RISK,
            self._risk_evaluator.evaluate(blocks),
        )

        await self._report(on_progress, ExamImportStage.RESOLVING_STRUCTURE, 75)
        questions = await self._run_stage(
            job,
            ExamImportStage.RESOLVING_STRUCTURE,
            self._structure_resolver.resolve(
                blocks,
                pre_validation_issues,
                media_crops=media_crops,
                job_id=job.job_id,
            ),
        )
        questions = sort_questions_by_source_order(questions, blocks)

        await self._report(on_progress, ExamImportStage.VALIDATING, 85)
        post_validation_issues = await self._run_stage(
            job,
            ExamImportStage.VALIDATING,
            self._post_validator.validate(blocks, questions),
        )
        # Block-level invalid LaTeX stays on the structure-resolver prompt only.
        # Teacher-facing issues are the structured questions (post-validation).
        issues = [
            issue
            for issue in pre_validation_issues
            if issue.issue_type != ReviewIssueType.INVALID_LATEX
        ]
        issues.extend(post_validation_issues)
        result = ExamImportResult(
            document_id=job.document_id,
            blocks=blocks,
            questions=questions,
            review_issues=issues,
        )

        await self._report(on_progress, ExamImportStage.SAVING_ARTIFACTS, 95)
        artifacts = await self._run_stage(
            job,
            ExamImportStage.SAVING_ARTIFACTS,
            self._artifact_store.save(
                job,
                preview,
                result,
                media_crops=media_crops,
            ),
        )

        return ExamImportPipelineResult(
            result=result,
            artifacts=artifacts,
            issue_summary=IssueSummary.from_issues(issues),
        )

    @staticmethod
    async def _report(
        callback: ProgressCallback | None,
        stage: ExamImportStage,
        percent: int,
    ) -> None:
        if callback is not None:
            await callback(stage, percent)

    @staticmethod
    async def _run_stage(
        job: ExamImportRequested,
        stage: ExamImportStage,
        operation: Awaitable[T],
    ) -> T:
        started = perf_counter()
        try:
            result = await operation
        except Exception:
            duration_ms = int((perf_counter() - started) * 1000)
            logger.exception(
                "exam_import_stage_failed jobId=%s messageId=%s correlationId=%s stage=%s durationMs=%s",
                job.job_id,
                job.message_id,
                job.correlation_id,
                stage,
                duration_ms,
            )
            raise

        duration_ms = int((perf_counter() - started) * 1000)
        logger.info(
            "exam_import_stage_completed jobId=%s messageId=%s correlationId=%s stage=%s durationMs=%s",
            job.job_id,
            job.message_id,
            job.correlation_id,
            stage,
            duration_ms,
        )
        return result


def _formula_crops_by_source_id(
    blocks: list,
    media_crops: list[CroppedMedia],
) -> Mapping[str, bytes]:
    by_id: dict[UUID, str] = {}
    for block in blocks:
        source_id = (block.metadata or {}).get("source_id")
        if isinstance(source_id, str) and source_id:
            by_id[block.block_id] = source_id
    out: dict[str, bytes] = {}
    for crop in media_crops:
        if crop.kind != "formula":
            continue
        source_id = by_id.get(crop.block_id)
        if source_id:
            out[source_id] = crop.png_bytes
    return out


def _reapply_crop_filenames(blocks: list, media_crops: list[CroppedMedia]) -> None:
    names = {crop.block_id: crop.filename for crop in media_crops}
    for block in blocks:
        filename = names.get(block.block_id)
        if filename:
            block.metadata["crop_filename"] = filename
