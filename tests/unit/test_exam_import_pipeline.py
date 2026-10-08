"""Pipeline orchestration tests using provider-independent fakes."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.pipelines.exam_import_pipeline import ExamImportPipeline
from app.schemas.exam_imports import (
    BlockType,
    DocumentBlock,
    ExamImportRequested,
    ExamImportStage,
    ObjectStorageReference,
    ReviewIssue,
    ReviewIssueType,
    RiskSeverity,
    SourceDocumentType,
    StructuredQuestion,
)
from app.services.exam_import_stages import (
    PreviewDocument,
    RawExtraction,
    SourceDocument,
    StoredExamImportArtifacts,
)


@pytest.mark.asyncio
async def test_pipeline_runs_stages_and_persists_result() -> None:
    job = ExamImportRequested(
        document_id=uuid4(),
        tenant_id=uuid4(),
        source=ObjectStorageReference(key="imports/job/source.pdf"),
        source_type=SourceDocumentType.PDF,
        original_file_name="source.pdf",
    )
    source = SourceDocument(b"pdf", SourceDocumentType.PDF, "source.pdf")
    preview = PreviewDocument(pdf_content=b"preview", page_count=1)
    extraction = RawExtraction(blocks=())
    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.TEXT,
        text="Cau 1",
    )
    issue = ReviewIssue(
        page_number=1,
        block_id=block.block_id,
        issue_type=ReviewIssueType.LOW_CONFIDENCE,
        severity=RiskSeverity.MEDIUM,
    )
    question = StructuredQuestion(
        sequence=1,
        stem="Cau 1",
        source_block_ids=[block.block_id],
    )
    artifacts = StoredExamImportArtifacts(
        result=ObjectStorageReference(key="imports/job/result.json"),
        preview=ObjectStorageReference(key="imports/job/preview.pdf"),
    )

    source_loader = AsyncMock()
    source_loader.load.return_value = source
    preview_generator = AsyncMock()
    preview_generator.generate.return_value = preview
    document_extractor = AsyncMock()
    document_extractor.extract.return_value = extraction
    formula_extractor = AsyncMock()
    formula_extractor.extract.return_value = []
    normalizer = AsyncMock()
    normalizer.normalize.return_value = [block]
    risk_evaluator = AsyncMock()
    risk_evaluator.evaluate.return_value = [issue]
    structure_resolver = AsyncMock()
    structure_resolver.resolve.return_value = [question]
    post_validator = AsyncMock()
    post_validator.validate.return_value = []
    artifact_store = AsyncMock()
    artifact_store.save.return_value = artifacts

    progress: list[tuple[ExamImportStage, int]] = []

    async def record_progress(stage: ExamImportStage, percent: int) -> None:
        progress.append((stage, percent))

    pipeline = ExamImportPipeline(
        source_loader,
        preview_generator,
        document_extractor,
        formula_extractor,
        normalizer,
        risk_evaluator,
        structure_resolver,
        post_validator,
        artifact_store,
    )

    outcome = await pipeline.run(job, record_progress)

    assert outcome.result.document_id == job.document_id
    assert outcome.result.blocks == [block]
    assert outcome.result.questions == [question]
    assert outcome.issue_summary.medium == 1
    assert outcome.artifacts == artifacts
    # Math-like order reports normalize before formulas (crop→pix), then risk→GPT.
    assert [stage for stage, _ in progress] == [
        ExamImportStage.DOWNLOADING,
        ExamImportStage.GENERATING_PREVIEW,
        ExamImportStage.EXTRACTING,
        ExamImportStage.NORMALIZING,
        ExamImportStage.PROCESSING_FORMULAS,
        ExamImportStage.EVALUATING_RISK,
        ExamImportStage.RESOLVING_STRUCTURE,
        ExamImportStage.VALIDATING,
        ExamImportStage.SAVING_ARTIFACTS,
    ]
    assert normalizer.normalize.await_count == 2
    formula_extractor.extract.assert_awaited()
    structure_resolver.resolve.assert_awaited_once_with(
        [block],
        [issue],
        media_crops=[],
        job_id=job.job_id,
    )
    artifact_store.save.assert_awaited_once_with(
        job,
        preview,
        outcome.result,
        media_crops=[],
    )


@pytest.mark.asyncio
async def test_pipeline_emits_questions_in_block_order_not_sequence() -> None:
    job = ExamImportRequested(
        document_id=uuid4(),
        tenant_id=uuid4(),
        source=ObjectStorageReference(key="imports/job/source.pdf"),
        source_type=SourceDocumentType.PDF,
        original_file_name="source.pdf",
    )
    source = SourceDocument(b"pdf", SourceDocumentType.PDF, "source.pdf")
    preview = PreviewDocument(pdf_content=b"preview", page_count=2)
    extraction = RawExtraction(blocks=())
    block_i = DocumentBlock(
        page_number=1,
        block_type=BlockType.TEXT,
        text="Câu 1 PHẦN I",
    )
    block_ii = DocumentBlock(
        page_number=2,
        block_type=BlockType.TEXT,
        text="Câu 1 PHẦN II",
    )
    artifacts = StoredExamImportArtifacts(
        result=ObjectStorageReference(key="imports/job/result.json"),
        preview=ObjectStorageReference(key="imports/job/preview.pdf"),
    )
    source_loader = AsyncMock()
    source_loader.load.return_value = source
    preview_generator = AsyncMock()
    preview_generator.generate.return_value = preview
    document_extractor = AsyncMock()
    document_extractor.extract.return_value = extraction
    formula_extractor = AsyncMock()
    formula_extractor.extract.return_value = []
    normalizer = AsyncMock()
    normalizer.normalize.return_value = [block_i, block_ii]
    risk_evaluator = AsyncMock()
    risk_evaluator.evaluate.return_value = []
    structure_resolver = AsyncMock()
    structure_resolver.resolve.return_value = [
        StructuredQuestion(
            sequence=1,
            stem="PHẦN II Câu 1",
            source_block_ids=[block_ii.block_id],
        ),
        StructuredQuestion(
            sequence=1,
            stem="PHẦN I Câu 1",
            source_block_ids=[block_i.block_id],
        ),
    ]
    post_validator = AsyncMock()
    post_validator.validate.return_value = []
    artifact_store = AsyncMock()
    artifact_store.save.return_value = artifacts

    pipeline = ExamImportPipeline(
        source_loader,
        preview_generator,
        document_extractor,
        formula_extractor,
        normalizer,
        risk_evaluator,
        structure_resolver,
        post_validator,
        artifact_store,
    )
    outcome = await pipeline.run(job)
    assert [q.stem for q in outcome.result.questions] == [
        "PHẦN I Câu 1",
        "PHẦN II Câu 1",
    ]
