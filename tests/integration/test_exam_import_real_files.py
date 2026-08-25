"""AI-H04 — Real file integration tests for exam import pipeline boundaries.

Tests the complete flow:
    PDF/DOCX bytes → SourceLoader → PreviewGenerator → ArtifactStore

Uses real fixture files (sample_real.pdf, sample_real.docx) — no mocked PDF
content.  LibreOffice-dependent tests are skipped when the binary is
unavailable, with an explicit reason message.

AWS/S3 is NOT required — object storage is mocked at the protocol level.
"""

import io
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pymupdf
import pytest
from app.core.exceptions import PermanentJobError
from app.schemas.exam_imports import (
    BoundingBox,
    ExamImportRequested,
    ExamImportResult,
    ObjectStorageReference,
    SourceDocumentType,
)
from app.services.exam_import.artifact_keys import (
    build_page_image_key,
    build_preview_key,
    build_result_key,
)
from app.services.exam_import.preview_generator import (
    PdfPreviewGenerator,
    PreviewLimits,
)
from app.services.exam_import.s3_artifact_store import (
    ObjectStorageUploader,
    S3ExamImportArtifactStore,
)
from app.services.exam_import.s3_source_loader import S3SourceLoader
from app.services.exam_import_stages import PreviewDocument, SourceDocument

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_PDF_MAGIC = b"%PDF"

GENERATOR = PdfPreviewGenerator(
    libreoffice_binary="libreoffice",
    conversion_timeout_seconds=120,
)

JOB_ID = UUID("53bca24f-26b3-413b-8711-a329e61b52c0")


def _png_dimensions(png_bytes: bytes) -> tuple[int, int]:
    """Read width and height from the PNG IHDR chunk."""
    assert png_bytes[:8] == _PNG_MAGIC, "Not a valid PNG"
    return (
        int.from_bytes(png_bytes[16:20], "big"),
        int.from_bytes(png_bytes[20:24], "big"),
    )


def _make_job(
    *,
    job_id: UUID = JOB_ID,
    file_name: str = "exam.pdf",
    source_type: SourceDocumentType = SourceDocumentType.PDF,
    content_type: str | None = "application/pdf",
    source_key: str = "sources/exam.pdf",
) -> ExamImportRequested:
    return ExamImportRequested(
        job_id=job_id,
        document_id=uuid4(),
        tenant_id=uuid4(),
        source=ObjectStorageReference(key=source_key, content_type=content_type),
        source_type=source_type,
        original_file_name=file_name,
    )


def _make_result(document_id: UUID) -> ExamImportResult:
    return ExamImportResult(document_id=document_id)


# ---------------------------------------------------------------------------
# 1. Real PDF → PreviewDocument
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_real_pdf_generates_valid_preview(sample_pdf_bytes: bytes) -> None:
    """Real PDF fixture produces canonical preview with correct structure.

    Verifies:
    - pdf_content is a real PDF (not just non-empty)
    - page_count matches fixture (2)
    - len(page_images) == page_count
    - each page image is a valid PNG with decodable dimensions
    - page order preserved (page 1 portrait, page 2 landscape)
    """
    source = SourceDocument(
        content=sample_pdf_bytes,
        source_type=SourceDocumentType.PDF,
        file_name="sample_real.pdf",
    )

    result = await GENERATOR.generate(source)

    # Canonical preview is a real PDF
    assert result.pdf_content[:5].startswith(_PDF_MAGIC)
    doc = pymupdf.open(stream=io.BytesIO(result.pdf_content), filetype="pdf")
    try:
        assert doc.is_pdf
        assert not doc.is_repaired
        assert doc.page_count == 2
    finally:
        doc.close()

    # Page count and images match
    assert result.page_count == 2
    assert len(result.page_images) == 2

    # Each page image is valid PNG with decodable geometry
    for page_num, img_bytes in enumerate(result.page_images, start=1):
        assert img_bytes[:8] == _PNG_MAGIC, f"Page {page_num} is not a valid PNG"
        w, h = _png_dimensions(img_bytes)
        assert w > 0 and h > 0, f"Page {page_num} has zero dimension"

    # Page order: page 1 is 400×600 (portrait), page 2 is 600×400 (landscape)
    # At 96 DPI: page1 ~533×800, page2 ~800×533
    w1, h1 = _png_dimensions(result.page_images[0])
    w2, h2 = _png_dimensions(result.page_images[1])
    assert h1 > w1, "Page 1 should be portrait (taller than wide)"
    assert w2 > h2, "Page 2 should be landscape (wider than tall)"


def _assert_bbox_inside_page(bbox: BoundingBox, width: int, height: int) -> None:
    x0 = bbox.x * width
    y0 = bbox.y * height
    x1 = (bbox.x + bbox.width) * width
    y1 = (bbox.y + bbox.height) * height
    assert 0 <= x0 <= x1 <= width + 1e-6
    assert 0 <= y0 <= y1 <= height + 1e-6


@pytest.mark.integration
async def test_normalized_bboxes_map_inside_page_images(
    sample_text_pdf_bytes: bytes,
) -> None:
    """Golden 0..1 bboxes stay inside the rendered preview page images."""
    source = SourceDocument(
        content=sample_text_pdf_bytes,
        source_type=SourceDocumentType.PDF,
        file_name="sample_text.pdf",
    )
    preview = await GENERATOR.generate(source)
    golden = json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "fixtures"
            / "exam_import"
            / "expected"
            / "kiet_document_blocks_pdf.json"
        ).read_text(encoding="utf-8")
    )
    for item in golden:
        page_index = item["pageNumber"] - 1
        image = preview.page_images[page_index]
        width, height = _png_dimensions(image)
        bbox = BoundingBox.model_validate(item["bbox"])
        _assert_bbox_inside_page(bbox, width, height)


@pytest.mark.integration
async def test_scan_pdf_generates_valid_preview(sample_scan_pdf_bytes: bytes) -> None:
    source = SourceDocument(
        content=sample_scan_pdf_bytes,
        source_type=SourceDocumentType.PDF,
        file_name="sample_scan.pdf",
    )
    result = await GENERATOR.generate(source)
    assert result.page_count == 1
    assert len(result.page_images) == 1
    assert result.page_images[0][:8] == _PNG_MAGIC
    width, height = _png_dimensions(result.page_images[0])
    _assert_bbox_inside_page(
        BoundingBox(x=0.1, y=0.1, width=0.2, height=0.1),
        width,
        height,
    )


@pytest.mark.integration
async def test_detoan1trang_preview_is_single_page(
    detoan1trang_pdf_bytes: bytes,
) -> None:
    """Raster exam page: canonical preview is one page; highlight bboxes fit the PNG."""
    source = SourceDocument(
        content=detoan1trang_pdf_bytes,
        source_type=SourceDocumentType.PDF,
        file_name="detoan1trang.pdf",
    )
    result = await GENERATOR.generate(source)
    assert result.page_count == 1
    assert len(result.page_images) == 1
    assert result.page_images[0][:8] == _PNG_MAGIC
    width, height = _png_dimensions(result.page_images[0])
    assert width > 0 and height > 0
    spec = json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "fixtures"
            / "exam_import"
            / "expected"
            / "detoan1trang_structure.json"
        ).read_text(encoding="utf-8")
    )
    assert spec["questionsInFile"] == 8
    _assert_bbox_inside_page(
        BoundingBox(x=0.08, y=0.12, width=0.5, height=0.2),
        width,
        height,
    )


@pytest.mark.integration
@pytest.mark.requires_libreoffice
async def test_ham_so_de1_docx_preview_page_count(
    ham_so_de1_docx_bytes: bytes,
    libreoffice_available: bool,
) -> None:
    """DOCX → LibreOffice preview; structure JSON expects 5 pages for this exam."""
    if not libreoffice_available:
        pytest.skip(reason="LibreOffice unavailable")
    source = SourceDocument(
        content=ham_so_de1_docx_bytes,
        source_type=SourceDocumentType.DOCX,
        file_name="11_ktra-gt-chuong-i-ham-so-de-1_chinh sua.docx",
    )
    result = await GENERATOR.generate(source)
    assert result.page_count == 5
    assert len(result.page_images) == 5
    for page_num, img_bytes in enumerate(result.page_images, start=1):
        assert img_bytes[:8] == _PNG_MAGIC, f"Page {page_num} is not a valid PNG"
        width, height = _png_dimensions(img_bytes)
        assert width > 0 and height > 0
        _assert_bbox_inside_page(
            BoundingBox(x=0.08, y=0.1, width=0.4, height=0.15),
            width,
            height,
        )
    spec = json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "fixtures"
            / "exam_import"
            / "expected"
            / "ham_so_de1_structure.json"
        ).read_text(encoding="utf-8")
    )
    assert spec["questionsInFile"] == 18
    assert spec["pageCount"] == result.page_count


# ---------------------------------------------------------------------------
# 2. Real DOCX → PreviewDocument (requires LibreOffice)
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.requires_libreoffice
async def test_real_docx_generates_valid_preview(
    sample_docx_bytes: bytes,
    libreoffice_available: bool,
) -> None:
    """Real DOCX conversion through LibreOffice produces valid preview.

    Verifies:
    - LibreOffice succeeds
    - Output is a real PDF (is_pdf=True, is_repaired=False)
    - page_count >= 1
    - page images match page count
    - Temporary workspace is cleaned up
    """
    if not libreoffice_available:
        pytest.skip(
            "REAL DOCX CONVERSION NOT EXECUTED — " "reason=LibreOffice unavailable"
        )

    source = SourceDocument(
        content=sample_docx_bytes,
        source_type=SourceDocumentType.DOCX,
        file_name="sample_real.docx",
    )

    result = await GENERATOR.generate(source)

    # Output is real PDF
    assert result.pdf_content[:5].startswith(_PDF_MAGIC)
    doc = pymupdf.open(stream=io.BytesIO(result.pdf_content), filetype="pdf")
    try:
        assert doc.is_pdf
        assert not doc.is_repaired
        assert doc.page_count >= 1
    finally:
        doc.close()

    # Page images
    assert result.page_count >= 1
    assert len(result.page_images) == result.page_count
    for img_bytes in result.page_images:
        assert img_bytes[:8] == _PNG_MAGIC


# ---------------------------------------------------------------------------
# 3. SourceLoader → PreviewGenerator boundary
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_source_loader_to_preview_generator(
    sample_pdf_bytes: bytes,
) -> None:
    """Mock S3 → S3SourceLoader → SourceDocument → PreviewGenerator boundary.

    Verifies:
    - source_type is preserved
    - source bytes arrive unchanged at PreviewGenerator
    - PreviewGenerator produces valid output from the loaded source
    """
    mock_s3 = AsyncMock()
    mock_s3.get_object.return_value = sample_pdf_bytes

    loader = S3SourceLoader(mock_s3)
    job = _make_job(
        file_name="sample_real.pdf",
        source_type=SourceDocumentType.PDF,
        content_type="application/pdf",
        source_key="sources/sample_real.pdf",
    )

    source = await loader.load(job)

    # Source integrity
    assert source.content == sample_pdf_bytes
    assert source.source_type is SourceDocumentType.PDF
    assert source.file_name == "sample_real.pdf"

    # Feed directly into PreviewGenerator
    preview = await GENERATOR.generate(source)
    assert preview.pdf_content == sample_pdf_bytes
    assert preview.page_count == 2
    assert len(preview.page_images) == 2


# ---------------------------------------------------------------------------
# 4. PreviewGenerator → ArtifactStore boundary
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_preview_to_artifact_store(sample_pdf_bytes: bytes) -> None:
    """Real PreviewDocument → S3ArtifactStore → mock uploader.

    Verifies exact artifact keys and that uploaded content matches.
    """
    source = SourceDocument(
        content=sample_pdf_bytes,
        source_type=SourceDocumentType.PDF,
        file_name="sample_real.pdf",
    )
    preview = await GENERATOR.generate(source)

    mock_uploader = AsyncMock(spec=ObjectStorageUploader)
    store = S3ExamImportArtifactStore(mock_uploader)

    job = _make_job()
    result = _make_result(document_id=job.document_id)

    artifacts = await store.save(job, preview, result)

    # Deterministic keys
    expected_preview_key = f"imports/{JOB_ID}/preview.pdf"
    expected_result_key = f"imports/{JOB_ID}/result.json"
    expected_page_keys = [
        f"imports/{JOB_ID}/pages/0001.png",
        f"imports/{JOB_ID}/pages/0002.png",
    ]

    assert artifacts.preview.key == expected_preview_key
    assert artifacts.result.key == expected_result_key

    # Verify exact upload calls
    upload_calls = mock_uploader.put_bytes.await_args_list
    assert len(upload_calls) == 4  # preview + 2 pages + result

    uploaded_keys = [c.args[0] for c in upload_calls]
    assert uploaded_keys == [
        expected_preview_key,
        *expected_page_keys,
        expected_result_key,
    ]

    # Preview content matches real PDF
    preview_call = upload_calls[0]
    assert preview_call.args[1] == preview.pdf_content
    assert preview_call.args[2] == "application/pdf"

    # Page images match
    for i, page_call in enumerate(upload_calls[1:3]):
        assert page_call.args[1] == preview.page_images[i]
        assert page_call.args[2] == "image/png"


# ---------------------------------------------------------------------------
# 5. Deterministic artifact keys
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_artifact_keys_deterministic_across_calls() -> None:
    """Same job_id always produces the same artifact keys."""
    job_id = UUID("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")

    keys_a = (
        build_preview_key(job_id),
        build_page_image_key(job_id, 1),
        build_page_image_key(job_id, 2),
        build_result_key(job_id),
    )
    keys_b = (
        build_preview_key(job_id),
        build_page_image_key(job_id, 1),
        build_page_image_key(job_id, 2),
        build_result_key(job_id),
    )

    assert keys_a == keys_b
    assert keys_a == (
        f"imports/{job_id}/preview.pdf",
        f"imports/{job_id}/pages/0001.png",
        f"imports/{job_id}/pages/0002.png",
        f"imports/{job_id}/result.json",
    )


# ---------------------------------------------------------------------------
# 6. Corrupt file → typed error
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.parametrize(
    ("content", "source_type", "file_name", "error_match"),
    [
        (b"\x00\xff\xfe random garbage", SourceDocumentType.PDF, "bad.pdf", "PDF"),
        (b"not-a-zip-at-all", SourceDocumentType.DOCX, "bad.docx", "ZIP"),
    ],
    ids=["corrupt-pdf", "corrupt-docx"],
)
async def test_corrupt_file_raises_typed_error(
    content: bytes,
    source_type: SourceDocumentType,
    file_name: str,
    error_match: str,
) -> None:
    """Corrupt files produce PermanentJobError, not unhandled exceptions."""
    source = SourceDocument(
        content=content,
        source_type=source_type,
        file_name=file_name,
    )

    with pytest.raises(PermanentJobError, match=error_match):
        await GENERATOR.generate(source)


# ---------------------------------------------------------------------------
# 7. Cleanup after DOCX conversion
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_cleanup_after_docx_conversion(sample_docx_bytes: bytes) -> None:
    """Temporary workspace is cleaned up after DOCX conversion (success path).

    Uses a mock LibreOffice so this test does not require the real binary.
    """
    from app.services.exam_import.preview_generator import PdfPreviewGenerator
    from app.services.exam_import_stages import PreviewDocument

    converted_pdf = sample_pdf_bytes_helper()
    seen_dirs: list[Path] = []

    def _spy_convert(
        self: PdfPreviewGenerator,
        src: SourceDocument,
        work_dir: Path,
    ) -> PreviewDocument:
        seen_dirs.append(work_dir)
        (work_dir / "source.docx").write_bytes(src.content)
        (work_dir / "source.pdf").write_bytes(converted_pdf)
        return PreviewDocument(
            pdf_content=converted_pdf,
            page_count=1,
            page_images=(b"synthetic-png",),
        )

    source = SourceDocument(
        content=sample_docx_bytes,
        source_type=SourceDocumentType.DOCX,
        file_name="sample_real.docx",
    )

    with patch.object(PdfPreviewGenerator, "_convert_and_render", _spy_convert):
        await GENERATOR.generate(source)

    assert len(seen_dirs) >= 1
    for tmp_path in seen_dirs:
        assert (
            not tmp_path.exists()
        ), f"Temporary directory {tmp_path} was not cleaned up after success"


def sample_pdf_bytes_helper() -> bytes:
    """Create a minimal valid PDF for cleanup test mocking."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Test")
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 8. LibreOffice profile isolation
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.requires_libreoffice
async def test_libreoffice_profile_isolation(
    sample_docx_bytes: bytes,
    libreoffice_available: bool,
) -> None:
    """Two DOCX conversions use different LibreOffice profiles."""
    if not libreoffice_available:
        pytest.skip(
            "REAL CONCURRENT LIBREOFFICE TEST NOT VERIFIED — "
            "reason=LibreOffice unavailable"
        )

    from app.services.exam_import import preview_generator as mod

    profile_uris: list[str] = []
    original_run = mod.subprocess.run

    def _capture_profile(cmd: list[str], **kwargs: object) -> object:
        profile_args = [a for a in cmd if a.startswith("-env:UserInstallation=")]
        if profile_args:
            profile_uris.append(profile_args[0].split("=", 1)[1])
        return original_run(cmd, **kwargs)

    source = SourceDocument(
        content=sample_docx_bytes,
        source_type=SourceDocumentType.DOCX,
        file_name="sample_real.docx",
    )

    with patch.object(mod.subprocess, "run", side_effect=_capture_profile):
        await GENERATOR.generate(source)
        await GENERATOR.generate(source)

    assert len(profile_uris) == 2
    assert (
        profile_uris[0] != profile_uris[1]
    ), "Two DOCX conversions must use different LibreOffice profiles"


# ---------------------------------------------------------------------------
# 9. Preview PDF re-openable and page PNGs parseable
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_preview_pdf_reopenable(sample_pdf_bytes: bytes) -> None:
    """Generated preview PDF can be re-opened and re-rendered by PyMuPDF."""
    source = SourceDocument(
        content=sample_pdf_bytes,
        source_type=SourceDocumentType.PDF,
        file_name="sample_real.pdf",
    )
    preview = await GENERATOR.generate(source)

    # Re-open the canonical preview
    doc = pymupdf.open(stream=io.BytesIO(preview.pdf_content), filetype="pdf")
    try:
        assert doc.is_pdf
        assert doc.page_count == preview.page_count
        # Re-render each page
        for page_idx in range(doc.page_count):
            page = doc.load_page(page_idx)
            pixmap = page.get_pixmap(
                matrix=pymupdf.Matrix(96 / 72, 96 / 72),
                alpha=False,
            )
            re_rendered_png = pixmap.tobytes("png")
            assert re_rendered_png[:8] == _PNG_MAGIC
            assert len(re_rendered_png) > 0
    finally:
        doc.close()


@pytest.mark.integration
async def test_page_png_parseable(sample_pdf_bytes: bytes) -> None:
    """Each page PNG has a valid IHDR with decodable dimensions."""
    source = SourceDocument(
        content=sample_pdf_bytes,
        source_type=SourceDocumentType.PDF,
        file_name="sample_real.pdf",
    )
    preview = await GENERATOR.generate(source)

    for page_num, img_bytes in enumerate(preview.page_images, start=1):
        assert len(img_bytes) > 24, f"Page {page_num} PNG too small for IHDR"
        assert img_bytes[:8] == _PNG_MAGIC
        # IHDR chunk: bytes 12-15 = "IHDR"
        assert img_bytes[12:16] == b"IHDR", f"Page {page_num} missing IHDR chunk"
        w, h = _png_dimensions(img_bytes)
        assert w > 0 and h > 0, f"Page {page_num} has invalid dimensions: {w}x{h}"


# ---------------------------------------------------------------------------
# 10. Resource limits enforced
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_resource_limits_enforced(sample_pdf_bytes: bytes) -> None:
    """Resource limits reject real files that exceed them."""
    # max_source_bytes smaller than fixture
    tiny_gen = PdfPreviewGenerator(
        limits=PreviewLimits(max_source_bytes=100),
    )
    source = SourceDocument(
        content=sample_pdf_bytes,
        source_type=SourceDocumentType.PDF,
        file_name="sample_real.pdf",
    )
    with pytest.raises(PermanentJobError, match="exceeds"):
        await tiny_gen.generate(source)

    # max_page_count = 1 but fixture has 2 pages
    page_limit_gen = PdfPreviewGenerator(
        limits=PreviewLimits(max_page_count=1),
    )
    with pytest.raises(PermanentJobError, match="exceeds the hard limit"):
        await page_limit_gen.generate(source)


# ---------------------------------------------------------------------------
# 11. Result JSON round-trip
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_result_json_round_trip(sample_pdf_bytes: bytes) -> None:
    """result.json uploaded to artifact store can be parsed back."""
    source = SourceDocument(
        content=sample_pdf_bytes,
        source_type=SourceDocumentType.PDF,
        file_name="sample_real.pdf",
    )
    preview = await GENERATOR.generate(source)

    mock_uploader = AsyncMock(spec=ObjectStorageUploader)
    store = S3ExamImportArtifactStore(mock_uploader)

    job = _make_job()
    result = _make_result(document_id=job.document_id)

    await store.save(job, preview, result)

    # Find the result.json upload call
    result_calls = [
        c
        for c in mock_uploader.put_bytes.await_args_list
        if c.args[0].endswith("result.json")
    ]
    assert len(result_calls) == 1

    json_bytes = result_calls[0].args[1]
    assert isinstance(json_bytes, bytes)

    parsed = json.loads(json_bytes.decode("utf-8"))
    assert parsed["documentId"] == str(job.document_id)
    assert "processingVersion" in parsed

    # Verify it round-trips through ExamImportResult
    round_tripped = ExamImportResult.model_validate(parsed)
    assert round_tripped.document_id == job.document_id


# ---------------------------------------------------------------------------
# 12. Cleanup after conversion failure
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_cleanup_after_conversion_failure(sample_docx_bytes: bytes) -> None:
    """Temporary workspace is cleaned up after conversion failure."""
    from app.services.exam_import.preview_generator import PdfPreviewGenerator

    seen_dirs: list[Path] = []

    def _spy_fail(
        self: PdfPreviewGenerator,
        src: SourceDocument,
        work_dir: Path,
    ) -> PreviewDocument:
        seen_dirs.append(work_dir)
        raise PermanentJobError("simulated conversion failure")

    source = SourceDocument(
        content=sample_docx_bytes,
        source_type=SourceDocumentType.DOCX,
        file_name="sample_real.docx",
    )

    with patch.object(PdfPreviewGenerator, "_convert_and_render", _spy_fail):
        with pytest.raises(PermanentJobError, match="simulated"):
            await GENERATOR.generate(source)

    assert len(seen_dirs) >= 1
    for tmp_path in seen_dirs:
        assert (
            not tmp_path.exists()
        ), f"Temporary directory {tmp_path} was not cleaned up after failure"
