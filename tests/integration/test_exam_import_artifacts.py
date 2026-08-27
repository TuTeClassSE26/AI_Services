"""AI-06 — Completed artifact verification without live S3.

PDF/DOCX bytes → PdfPreviewGenerator → S3ExamImportArtifactStore (mock uploader).
Asserts preview.pdf, page PNGs, and result.json parse as ExamImportResult.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from app.schemas.exam_imports import (
    BlockType,
    BoundingBox,
    Candidate,
    CandidateSource,
    DocumentBlock,
    ExamImportRequested,
    ExamImportResult,
    ObjectStorageReference,
    QuestionChoice,
    SourceDocumentType,
    StructuredQuestion,
)
from app.services.exam_import.artifact_keys import (
    build_page_image_key,
    build_preview_key,
    build_result_key,
)
from app.services.exam_import.preview_generator import PdfPreviewGenerator
from app.services.exam_import.s3_artifact_store import (
    ObjectStorageUploader,
    S3ExamImportArtifactStore,
)
from app.services.exam_import_stages import SourceDocument

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_PDF_MAGIC = b"%PDF"
_JOB_ID = UUID("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
GENERATOR = PdfPreviewGenerator()


def _job(*, file_name: str, source_type: SourceDocumentType) -> ExamImportRequested:
    return ExamImportRequested(
        job_id=_JOB_ID,
        document_id=uuid4(),
        tenant_id=uuid4(),
        source=ObjectStorageReference(key=f"sources/{file_name}"),
        source_type=source_type,
        original_file_name=file_name,
    )


def _rich_result(document_id: UUID) -> ExamImportResult:
    block_id = uuid4()
    return ExamImportResult(
        document_id=document_id,
        blocks=[
            DocumentBlock(
                block_id=block_id,
                page_number=1,
                block_type=BlockType.TEXT,
                bbox=BoundingBox(x=0.1, y=0.1, width=0.8, height=0.05),
                text="Câu 1. Sample stem",
                candidates=[
                    Candidate(
                        source=CandidateSource.AZURE,
                        value="Câu 1. Sample stem",
                        confidence=0.9,
                    )
                ],
            )
        ],
        questions=[
            StructuredQuestion(
                sequence=1,
                stem="Câu 1. Sample stem",
                choices=[
                    QuestionChoice(label="A", content="1", source_block_ids=[block_id]),
                    QuestionChoice(label="B", content="2", source_block_ids=[block_id]),
                    QuestionChoice(label="C", content="3", source_block_ids=[block_id]),
                    QuestionChoice(label="D", content="4", source_block_ids=[block_id]),
                ],
                source_block_ids=[block_id],
            )
        ],
        review_issues=[],
    )


def _assert_preview_and_pages(
    uploads: list,
    *,
    page_count: int,
) -> tuple[bytes, list[bytes], bytes]:
    preview_key = build_preview_key(_JOB_ID)
    result_key = build_result_key(_JOB_ID)
    page_keys = [build_page_image_key(_JOB_ID, i) for i in range(1, page_count + 1)]

    by_key = {call.args[0]: call for call in uploads}
    assert preview_key in by_key
    assert result_key in by_key
    for key in page_keys:
        assert key in by_key

    preview_bytes = by_key[preview_key].args[1]
    assert preview_bytes.startswith(_PDF_MAGIC)
    assert by_key[preview_key].args[2] == "application/pdf"

    page_bytes_list: list[bytes] = []
    for key in page_keys:
        page_bytes = by_key[key].args[1]
        assert page_bytes.startswith(_PNG_MAGIC)
        assert by_key[key].args[2] == "image/png"
        page_bytes_list.append(page_bytes)

    result_bytes = by_key[result_key].args[1]
    assert by_key[result_key].args[2] == "application/json"
    return preview_bytes, page_bytes_list, result_bytes


@pytest.mark.integration
async def test_ai06_pdf_artifacts_preview_pages_and_result_json(
    sample_pdf_bytes: bytes,
) -> None:
    """AI-06: preview.pdf + page PNGs + ExamImportResult round-trip (mock S3)."""
    source = SourceDocument(
        content=sample_pdf_bytes,
        source_type=SourceDocumentType.PDF,
        file_name="sample_real.pdf",
    )
    preview = await GENERATOR.generate(source)
    assert preview.page_count >= 1
    assert len(preview.page_images) == preview.page_count

    job = _job(file_name="sample_real.pdf", source_type=SourceDocumentType.PDF)
    result = _rich_result(job.document_id)
    mock_uploader = AsyncMock(spec=ObjectStorageUploader)
    artifacts = await S3ExamImportArtifactStore(mock_uploader).save(
        job, preview, result
    )

    assert artifacts.preview.key == build_preview_key(_JOB_ID)
    assert artifacts.result.key == build_result_key(_JOB_ID)

    _preview_b, page_bytes_list, result_bytes = _assert_preview_and_pages(
        mock_uploader.put_bytes.await_args_list,
        page_count=preview.page_count,
    )
    assert len(page_bytes_list) == preview.page_count

    parsed = ExamImportResult.model_validate_json(result_bytes)
    assert parsed.document_id == job.document_id
    assert len(parsed.blocks) == 1
    assert len(parsed.questions) == 1
    assert parsed.questions[0].sequence == 1
    assert len(parsed.questions[0].choices) == 4
    assert parsed.processing_version == "exam-import-v1"


@pytest.mark.integration
@pytest.mark.requires_libreoffice
async def test_ai06_docx_artifacts_preview_pages_and_result_json(
    sample_docx_bytes: bytes,
    libreoffice_available: bool,
) -> None:
    """AI-06 DOCX path: LibreOffice preview then same artifact checks."""
    if not libreoffice_available:
        pytest.skip(reason="LibreOffice unavailable")

    source = SourceDocument(
        content=sample_docx_bytes,
        source_type=SourceDocumentType.DOCX,
        file_name="sample_real.docx",
    )
    preview = await GENERATOR.generate(source)
    assert preview.page_count >= 1
    assert preview.pdf_content.startswith(_PDF_MAGIC)

    job = _job(file_name="sample_real.docx", source_type=SourceDocumentType.DOCX)
    result = _rich_result(job.document_id)
    mock_uploader = AsyncMock(spec=ObjectStorageUploader)
    await S3ExamImportArtifactStore(mock_uploader).save(job, preview, result)

    _preview_b, page_bytes_list, result_bytes = _assert_preview_and_pages(
        mock_uploader.put_bytes.await_args_list,
        page_count=preview.page_count,
    )
    assert len(page_bytes_list) == preview.page_count
    parsed = json.loads(result_bytes.decode("utf-8"))
    round_trip = ExamImportResult.model_validate(parsed)
    assert round_trip.document_id == job.document_id
    assert round_trip.questions[0].stem.startswith("Câu 1")
