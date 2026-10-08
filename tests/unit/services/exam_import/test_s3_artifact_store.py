"""Unit tests for S3ExamImportArtifactStore."""

import json
from unittest.mock import AsyncMock, call
from uuid import UUID, uuid4

import pytest
from app.core.exceptions import PermanentJobError, RetryableJobError
from app.schemas.exam_imports import (
    BlockType,
    DocumentBlock,
    ExamImportRequested,
    ExamImportResult,
    ObjectStorageReference,
    QuestionChoice,
    ReviewIssue,
    ReviewIssueType,
    RiskSeverity,
    SourceDocumentType,
    StructuredQuestion,
)
from app.services.exam_import.s3_artifact_store import (
    ObjectStorageUploader,
    S3ArtifactStore,
    S3ExamImportArtifactStore,
    S3Uploader,
)
from app.services.exam_import_stages import PreviewDocument, StoredExamImportArtifacts


def _make_job(job_id: UUID | None = None) -> ExamImportRequested:
    return ExamImportRequested(
        job_id=job_id or UUID("53bca24f-26b3-413b-8711-a329e61b52c0"),
        document_id=uuid4(),
        tenant_id=uuid4(),
        source=ObjectStorageReference(key="sources/exam.pdf"),
        source_type=SourceDocumentType.PDF,
        original_file_name="exam.pdf",
    )


def _make_preview(
    pdf_content: bytes = b"%PDF-1.4 preview content",
    page_count: int = 2,
    page_images: tuple[bytes, ...] = (b"png-page-1", b"png-page-2"),
) -> PreviewDocument:
    return PreviewDocument(
        pdf_content=pdf_content,
        page_count=page_count,
        page_images=page_images,
    )


def _make_result(document_id: UUID | None = None) -> ExamImportResult:
    doc_id = document_id or uuid4()
    block_id = uuid4()
    return ExamImportResult(
        document_id=doc_id,
        blocks=[
            DocumentBlock(
                block_id=block_id,
                page_number=1,
                block_type=BlockType.TEXT,
                text="Câu 1: Hàm số f(x)",
            )
        ],
        questions=[
            StructuredQuestion(
                sequence=1,
                stem="Hàm số f(x)",
                choices=[
                    QuestionChoice(label="A", content="1", source_block_ids=[block_id])
                ],
                source_block_ids=[block_id],
            )
        ],
        review_issues=[
            ReviewIssue(
                page_number=1,
                issue_type=ReviewIssueType.LOW_CONFIDENCE,
                severity=RiskSeverity.LOW,
            )
        ],
    )


@pytest.mark.asyncio
async def test_save_happy_path_uploads_all_artifacts() -> None:
    client = AsyncMock(spec=S3Uploader)
    store = S3ExamImportArtifactStore(client)

    job_id = UUID("53bca24f-26b3-413b-8711-a329e61b52c0")
    job = _make_job(job_id=job_id)
    preview = _make_preview(page_count=2, page_images=(b"img1", b"img2"))
    result = _make_result(document_id=job.document_id)

    artifacts: StoredExamImportArtifacts = await store.save(job, preview, result)

    assert artifacts.preview.key == f"imports/{job_id}/preview.pdf"
    assert artifacts.result.key == f"imports/{job_id}/result.json"

    expected_calls = [
        call(
            f"imports/{job_id}/preview.pdf",
            preview.pdf_content,
            "application/pdf",
        ),
        call(
            f"imports/{job_id}/pages/0001.png",
            b"img1",
            "image/png",
        ),
        call(
            f"imports/{job_id}/pages/0002.png",
            b"img2",
            "image/png",
        ),
        call(
            f"imports/{job_id}/result.json",
            result.model_dump_json(by_alias=True).encode("utf-8"),
            "application/json",
        ),
    ]

    assert client.put_bytes.await_count == 4
    client.put_bytes.assert_has_awaits(expected_calls, any_order=False)


@pytest.mark.asyncio
async def test_save_uploads_media_crops_before_result() -> None:
    from app.services.exam_import.media_crop import CroppedMedia

    client = AsyncMock(spec=S3Uploader)
    store = S3ExamImportArtifactStore(client)

    job_id = UUID("53bca24f-26b3-413b-8711-a329e61b52c0")
    job = _make_job(job_id=job_id)
    preview = _make_preview(page_count=1, page_images=(b"img1",))
    result = _make_result(document_id=job.document_id)
    crops = [
        CroppedMedia(
            filename="table_1.png",
            kind="table",
            page_number=1,
            block_id=uuid4(),
            png_bytes=b"png-table",
        ),
        CroppedMedia(
            filename="fig_1.png",
            kind="figure",
            page_number=1,
            block_id=uuid4(),
            png_bytes=b"png-fig",
        ),
    ]

    await store.save(job, preview, result, media_crops=crops)

    assert client.put_bytes.await_count == 5
    client.put_bytes.assert_any_await(
        f"imports/{job_id}/crops/table_1.png",
        b"png-table",
        "image/png",
    )
    client.put_bytes.assert_any_await(
        f"imports/{job_id}/crops/fig_1.png",
        b"png-fig",
        "image/png",
    )
    # Crops land before result.json
    keys = [c.args[0] for c in client.put_bytes.await_args_list]
    assert keys.index(f"imports/{job_id}/crops/table_1.png") < keys.index(
        f"imports/{job_id}/result.json"
    )


@pytest.mark.asyncio
async def test_save_skips_formula_crops_by_default() -> None:
    from app.services.exam_import.media_crop import CroppedMedia

    client = AsyncMock(spec=S3Uploader)
    store = S3ExamImportArtifactStore(client, keep_formula_crops=False)

    job_id = UUID("53bca24f-26b3-413b-8711-a329e61b52c0")
    job = _make_job(job_id=job_id)
    preview = _make_preview(page_count=1, page_images=(b"img1",))
    result = _make_result(document_id=job.document_id)
    crops = [
        CroppedMedia(
            filename="fig_1.png",
            kind="figure",
            page_number=1,
            block_id=uuid4(),
            png_bytes=b"png-fig",
        ),
        CroppedMedia(
            filename="formula_1.png",
            kind="formula",
            page_number=1,
            block_id=uuid4(),
            png_bytes=b"png-fml",
        ),
    ]

    await store.save(job, preview, result, media_crops=crops)

    keys = [c.args[0] for c in client.put_bytes.await_args_list]
    assert f"imports/{job_id}/crops/fig_1.png" in keys
    assert f"imports/{job_id}/crops/formula_1.png" not in keys


@pytest.mark.asyncio
async def test_save_keeps_formula_crops_when_enabled() -> None:
    from app.services.exam_import.media_crop import CroppedMedia

    client = AsyncMock(spec=S3Uploader)
    store = S3ExamImportArtifactStore(client, keep_formula_crops=True)

    job_id = UUID("53bca24f-26b3-413b-8711-a329e61b52c0")
    job = _make_job(job_id=job_id)
    preview = _make_preview(page_count=1, page_images=(b"img1",))
    result = _make_result(document_id=job.document_id)
    crops = [
        CroppedMedia(
            filename="formula_1.png",
            kind="formula",
            page_number=1,
            block_id=uuid4(),
            png_bytes=b"png-fml",
        ),
    ]

    await store.save(job, preview, result, media_crops=crops)

    client.put_bytes.assert_any_await(
        f"imports/{job_id}/crops/formula_1.png",
        b"png-fml",
        "image/png",
    )


@pytest.mark.asyncio
async def test_idempotent_retry_uses_same_deterministic_keys() -> None:
    client = AsyncMock(spec=S3Uploader)
    store = S3ExamImportArtifactStore(client)

    job = _make_job()
    preview = _make_preview()
    result = _make_result(document_id=job.document_id)

    res1 = await store.save(job, preview, result)
    res2 = await store.save(job, preview, result)

    assert res1.preview.key == res2.preview.key
    assert res1.result.key == res2.result.key
    assert res1.preview.key == f"imports/{job.job_id}/preview.pdf"
    assert res1.result.key == f"imports/{job.job_id}/result.json"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("pdf_content", "page_count", "page_images", "error_match"),
    [
        (b"", 1, (b"img1",), "empty"),
        (b"pdf", 0, (), "at least 1"),
        (b"pdf", -1, (), "at least 1"),
        (b"pdf", 2, (b"img1",), "does not match"),
        (b"pdf", 2, (b"img1", b"img2", b"img3"), "does not match"),
        (b"pdf", 2, (b"img1", b""), "content is empty"),
    ],
)
async def test_invalid_preview_invariants_raise_permanent_error(
    pdf_content: bytes,
    page_count: int,
    page_images: tuple[bytes, ...],
    error_match: str,
) -> None:
    client = AsyncMock(spec=S3Uploader)
    store = S3ExamImportArtifactStore(client)
    job = _make_job()
    preview = PreviewDocument(
        pdf_content=pdf_content,
        page_count=page_count,
        page_images=page_images,
    )
    result = _make_result()

    with pytest.raises(PermanentJobError, match=error_match):
        await store.save(job, preview, result)

    client.put_bytes.assert_not_awaited()


@pytest.mark.asyncio
async def test_result_json_serialization_validity() -> None:
    client = AsyncMock(spec=S3Uploader)
    store = S3ExamImportArtifactStore(client)
    job = _make_job()
    preview = _make_preview()
    result = _make_result(document_id=job.document_id)

    await store.save(job, preview, result)

    result_call = [
        c
        for c in client.put_bytes.await_args_list
        if c.args[0] == f"imports/{job.job_id}/result.json"
    ][0]

    raw_json_bytes = result_call.args[1]
    assert isinstance(raw_json_bytes, bytes)

    decoded_json = raw_json_bytes.decode("utf-8")
    parsed_dict = json.loads(decoded_json)

    assert parsed_dict["documentId"] == str(job.document_id)
    assert parsed_dict["processingVersion"] == "exam-import-v1"
    assert len(parsed_dict["blocks"]) == 1
    assert len(parsed_dict["questions"]) == 1
    assert "blockId" in parsed_dict["blocks"][0]
    assert "pageNumber" in parsed_dict["blocks"][0]
    assert "reviewIssues" in parsed_dict


@pytest.mark.asyncio
async def test_typed_storage_failure_is_propagated() -> None:
    client = AsyncMock(spec=ObjectStorageUploader)
    client.put_bytes.side_effect = RetryableJobError("Upstream retryable error")
    store = S3ExamImportArtifactStore(client)

    job = _make_job()
    preview = _make_preview()
    result = _make_result(document_id=job.document_id)

    with pytest.raises(RetryableJobError):
        await store.save(job, preview, result)


@pytest.mark.asyncio
async def test_unclassified_storage_failure_is_not_reclassified() -> None:
    client = AsyncMock(spec=ObjectStorageUploader)
    client.put_bytes.side_effect = PermissionError("local provider denied access")
    store = S3ExamImportArtifactStore(client)
    job = _make_job()

    with pytest.raises(PermissionError, match="denied access"):
        await store.save(
            job,
            _make_preview(),
            _make_result(document_id=job.document_id),
        )


@pytest.mark.asyncio
async def test_partial_upload_failure_behavior() -> None:
    client = AsyncMock(spec=S3Uploader)
    job = _make_job()
    preview = _make_preview(page_count=2, page_images=(b"img1", b"img2"))
    result = _make_result(document_id=job.document_id)

    # The storage adapter classifies a temporary failure on page 2.
    async def side_effect(s3_key: str, content: bytes, content_type: str) -> None:
        if s3_key == f"imports/{job.job_id}/pages/0002.png":
            raise RetryableJobError(f"Temporary failure for {s3_key}")

    client.put_bytes.side_effect = side_effect
    store = S3ExamImportArtifactStore(client)

    with pytest.raises(RetryableJobError, match="0002.png"):
        await store.save(job, preview, result)

    # First attempt uploaded preview.pdf and page 1 before page 2 failed
    assert client.put_bytes.await_count == 3

    # Reset side effect for second attempt (retry succeeds)
    client.put_bytes.reset_mock()
    client.put_bytes.side_effect = None

    res = await store.save(job, preview, result)
    assert res.preview.key == f"imports/{job.job_id}/preview.pdf"
    assert res.result.key == f"imports/{job.job_id}/result.json"


@pytest.mark.asyncio
@pytest.mark.parametrize("artifact_prefix", ["exam-import-dev", "staging/imports"])
async def test_custom_artifact_prefix_changes_all_keys(artifact_prefix: str) -> None:
    client = AsyncMock(spec=ObjectStorageUploader)
    store = S3ExamImportArtifactStore(
        client,
        artifact_prefix=artifact_prefix,
    )
    job = _make_job()

    artifacts = await store.save(
        job,
        _make_preview(page_count=1, page_images=(b"img",)),
        _make_result(document_id=job.document_id),
    )

    expected_prefix = f"{artifact_prefix}/{job.job_id}"
    assert artifacts.preview.key == f"{expected_prefix}/preview.pdf"
    assert artifacts.result.key == f"{expected_prefix}/result.json"
    assert [item.args[0] for item in client.put_bytes.await_args_list] == [
        f"{expected_prefix}/preview.pdf",
        f"{expected_prefix}/pages/0001.png",
        f"{expected_prefix}/result.json",
    ]


@pytest.mark.asyncio
async def test_mismatched_result_document_is_rejected_before_upload() -> None:
    client = AsyncMock(spec=ObjectStorageUploader)
    store = S3ExamImportArtifactStore(client)
    job = _make_job()

    with pytest.raises(PermanentJobError, match="does not match"):
        await store.save(job, _make_preview(), _make_result())

    client.put_bytes.assert_not_awaited()


@pytest.mark.parametrize(
    "prefix",
    [
        "",
        " imports",
        "/imports",
        "imports/",
        "../imports",
        "imports//stage",
        "imports/../stage",
        "imports\\stage",
        "imports/\x00stage",
    ],
)
def test_invalid_artifact_prefix_fails_at_construction(prefix: str) -> None:
    with pytest.raises(PermanentJobError, match="deployment configuration"):
        S3ExamImportArtifactStore(
            AsyncMock(spec=ObjectStorageUploader),
            artifact_prefix=prefix,
        )


@pytest.mark.asyncio
async def test_s3_uploader_name_remains_backwards_compatible() -> None:
    legacy_uploader = AsyncMock(spec=S3Uploader)

    await legacy_uploader.put_bytes(
        s3_key="imports/job/result.json",
        content=b"{}",
        content_type="application/json",
    )

    legacy_uploader.put_bytes.assert_awaited_once_with(
        s3_key="imports/job/result.json",
        content=b"{}",
        content_type="application/json",
    )
    assert S3ArtifactStore is S3ExamImportArtifactStore


@pytest.mark.asyncio
async def test_serialization_failure_is_permanent_and_preflighted() -> None:
    client = AsyncMock(spec=ObjectStorageUploader)
    store = S3ExamImportArtifactStore(client)
    job = _make_job()
    result = _make_result(document_id=job.document_id)
    result.blocks[0].metadata["notSerializable"] = object()

    with pytest.raises(PermanentJobError, match="serialize"):
        await store.save(job, _make_preview(), result)

    client.put_bytes.assert_not_awaited()


@pytest.mark.asyncio
async def test_save_uploads_cached_mathpix_artifacts() -> None:
    from app.clients.mathpix_client import MathpixDocumentResult, MathpixFigure

    class _Processor:
        result = MathpixDocumentResult(
            pdf_id="pdf-1",
            mmd="# exam",
            lines_json=b'{"pages":[]}',
            mmd_zip=b"PK",
            pages=(),
            figures=(
                MathpixFigure(
                    filename="fig_001.png",
                    content=b"png",
                    content_type="image/png",
                ),
            ),
        )

    client = AsyncMock(spec=S3Uploader)
    store = S3ExamImportArtifactStore(client, mathpix_processor=_Processor())
    job = _make_job()
    preview = _make_preview(page_count=1, page_images=(b"img1",))
    result = _make_result(document_id=job.document_id)

    await store.save(job, preview, result)

    uploaded_keys = [item.args[0] for item in client.put_bytes.await_args_list]
    assert f"imports/{job.job_id}/mathpix/result.mmd" in uploaded_keys
    assert f"imports/{job.job_id}/mathpix/lines.json" in uploaded_keys
    assert f"imports/{job.job_id}/mathpix/result.mmd.zip" in uploaded_keys
    assert f"imports/{job.job_id}/figures/fig_001.png" in uploaded_keys
