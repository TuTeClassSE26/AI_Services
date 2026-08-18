"""Deterministic orchestration for importing PDF/DOCX exams."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.schemas.exam_imports import (
    ExamImportRequested,
    ExamImportResult,
    ExamImportStage,
    IssueSummary,
)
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


@dataclass(frozen=True, slots=True)
class ExamImportPipelineResult:
    result: ExamImportResult
    artifacts: StoredExamImportArtifacts
    issue_summary: IssueSummary


class ExamImportPipeline:
    """Run provider-independent stages in a fixed, observable order."""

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
        await self._report(on_progress, ExamImportStage.DOWNLOADING, 5)
        source = await self._source_loader.load(job)

        await self._report(on_progress, ExamImportStage.GENERATING_PREVIEW, 15)
        preview = await self._preview_generator.generate(source)

        await self._report(on_progress, ExamImportStage.EXTRACTING, 30)
        extraction = await self._document_extractor.extract(source, preview)

        await self._report(on_progress, ExamImportStage.PROCESSING_FORMULAS, 45)
        formula_candidates = await self._formula_extractor.extract(
            source,
            preview,
            extraction,
        )

        await self._report(on_progress, ExamImportStage.NORMALIZING, 55)
        blocks = await self._normalizer.normalize(extraction, formula_candidates)

        await self._report(on_progress, ExamImportStage.EVALUATING_RISK, 65)
        pre_validation_issues = await self._risk_evaluator.evaluate(blocks)

        await self._report(on_progress, ExamImportStage.RESOLVING_STRUCTURE, 75)
        questions = await self._structure_resolver.resolve(
            blocks,
            pre_validation_issues,
        )

        await self._report(on_progress, ExamImportStage.VALIDATING, 85)
        post_validation_issues = await self._post_validator.validate(
            blocks,
            questions,
        )
        issues = [*pre_validation_issues, *post_validation_issues]
        result = ExamImportResult(
            document_id=job.document_id,
            blocks=blocks,
            questions=questions,
            review_issues=issues,
        )

        await self._report(on_progress, ExamImportStage.SAVING_ARTIFACTS, 95)
        artifacts = await self._artifact_store.save(job, preview, result)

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
