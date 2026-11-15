"""Unit tests for the in-memory S3 exam source loader and artifact keys."""

from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from app.core.exceptions import PermanentJobError, RetryableJobError
from app.schemas.exam_imports import (
    ExamImportRequested,
    ObjectStorageReference,
    SourceDocumentType,
)
from app.services.exam_import.artifact_keys import (
    build_crop_key,
    build_figure_key,
    build_gpt_structure_batch_key,
    build_mathpix_lines_key,
    build_mathpix_mmd_key,
    build_mathpix_zip_key,
    build_page_image_key,
    build_preview_key,
    build_result_key,
)
from app.services.exam_import.s3_source_loader import (
    S3Downloader,
    S3SourceLoader,
)


def _make_job(
    *,
    file_name: str = "exam.pdf",
    source_type: SourceDocumentType = SourceDocumentType.PDF,
    content_type: str | None = "application/pdf",
    source_key: str | None = None,
) -> ExamImportRequested:
    return ExamImportRequested(
        document_id=uuid4(),
        tenant_id=uuid4(),
        source=ObjectStorageReference(
            key=source_key if source_key is not None else f"sources/{file_name}",
            content_type=content_type,
        ),
        source_type=source_type,
        original_file_name=file_name,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("file_name", "source_type", "content_type", "file_bytes"),
    [
        ("exam.pdf", SourceDocumentType.PDF, "application/pdf", b"pdf-bytes"),
        (
            "exam.docx",
            SourceDocumentType.DOCX,
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            b"docx-bytes",
        ),
        (
            "slides.pptx",
            SourceDocumentType.PPTX,
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            b"pptx-bytes",
        ),
        ("legacy.doc", SourceDocumentType.DOC, "application/msword", b"doc-bytes"),
        ("paper.wpd", SourceDocumentType.WPD, "application/vnd.wordperfect", b"wpd"),
        (
            "notes.odt",
            SourceDocumentType.ODT,
            "application/vnd.oasis.opendocument.text",
            b"odt-bytes",
        ),
    ],
)
async def test_load_returns_downloaded_source_document(
    file_name: str,
    source_type: SourceDocumentType,
    content_type: str,
    file_bytes: bytes,
) -> None:
    client = AsyncMock(spec=S3Downloader)
    client.get_object.return_value = file_bytes
    job = _make_job(
        file_name=file_name,
        source_type=source_type,
        content_type=content_type,
    )

    source = await S3SourceLoader(client).load(job)

    assert source.content == file_bytes
    assert source.source_type is source_type
    assert source.file_name == file_name
    client.get_object.assert_awaited_once_with(job.source.key)


@pytest.mark.asyncio
async def test_missing_s3_object_is_permanent() -> None:
    client = AsyncMock(spec=S3Downloader)
    client.get_object.side_effect = FileNotFoundError("missing")

    with pytest.raises(PermanentJobError, match="does not exist"):
        await S3SourceLoader(client).load(_make_job())


@pytest.mark.asyncio
async def test_empty_s3_object_is_permanent() -> None:
    client = AsyncMock(spec=S3Downloader)
    client.get_object.return_value = b""

    with pytest.raises(PermanentJobError, match="empty"):
        await S3SourceLoader(client).load(_make_job())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("file_name", "source_type", "content_type"),
    [
        ("exam.txt", SourceDocumentType.PDF, None),
        ("exam.pdf", SourceDocumentType.DOCX, "application/pdf"),
        ("exam.pdf", SourceDocumentType.PDF, "text/plain"),
    ],
)
async def test_unsupported_or_mismatched_source_metadata_is_permanent(
    file_name: str,
    source_type: SourceDocumentType,
    content_type: str | None,
) -> None:
    client = AsyncMock(spec=S3Downloader)
    job = _make_job(
        file_name=file_name,
        source_type=source_type,
        content_type=content_type,
    )

    with pytest.raises(PermanentJobError):
        await S3SourceLoader(client).load(job)

    client.get_object.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "job",
    [
        _make_job(source_key=" "),
        _make_job(file_name=" ", content_type=None),
    ],
)
async def test_missing_required_source_metadata_is_permanent(
    job: ExamImportRequested,
) -> None:
    client = AsyncMock(spec=S3Downloader)

    with pytest.raises(PermanentJobError, match="missing"):
        await S3SourceLoader(client).load(job)

    client.get_object.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("download_error", [TimeoutError(), ConnectionError()])
async def test_temporary_download_failure_is_retryable(
    download_error: Exception,
) -> None:
    client = AsyncMock(spec=S3Downloader)
    client.get_object.side_effect = download_error

    with pytest.raises(RetryableJobError, match="temporarily"):
        await S3SourceLoader(client).load(_make_job())


def test_artifact_keys_are_deterministic_for_same_job() -> None:
    job_id = UUID("53bca24f-26b3-413b-8711-a329e61b52c0")

    assert build_preview_key(job_id) == build_preview_key(job_id)
    assert build_result_key(job_id) == build_result_key(job_id)
    assert build_page_image_key(job_id, 1) == build_page_image_key(job_id, 1)
    assert build_preview_key(job_id) == f"imports/{job_id}/preview.pdf"
    assert build_result_key(job_id) == f"imports/{job_id}/result.json"
    assert build_page_image_key(job_id, 1) == f"imports/{job_id}/pages/0001.png"
    assert build_mathpix_mmd_key(job_id) == f"imports/{job_id}/mathpix/result.mmd"
    assert build_mathpix_lines_key(job_id) == f"imports/{job_id}/mathpix/lines.json"
    assert build_mathpix_zip_key(job_id) == f"imports/{job_id}/mathpix/result.mmd.zip"
    assert (
        build_figure_key(job_id, "fig_001.png")
        == f"imports/{job_id}/figures/fig_001.png"
    )
    assert build_crop_key(job_id, "table_1.png") == (
        f"imports/{job_id}/crops/table_1.png"
    )
    assert build_gpt_structure_batch_key(job_id, "ab" * 16) == (
        f"imports/{job_id}/gpt-structure/{'ab' * 16}.json"
    )
    assert "original" not in build_preview_key(job_id)
    assert "original" not in build_result_key(job_id)
    assert "original" not in build_page_image_key(job_id, 1)


def test_artifact_keys_change_for_different_jobs() -> None:
    first_job_id = uuid4()
    second_job_id = uuid4()

    assert build_preview_key(first_job_id) != build_preview_key(second_job_id)
    assert build_result_key(first_job_id) != build_result_key(second_job_id)
    assert build_page_image_key(first_job_id, 1) != build_page_image_key(
        second_job_id,
        1,
    )


def test_page_image_keys_change_for_different_pages() -> None:
    job_id = uuid4()

    assert build_page_image_key(job_id, 1) != build_page_image_key(job_id, 2)


def test_page_image_key_rejects_non_positive_page_number() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        build_page_image_key(uuid4(), 0)
