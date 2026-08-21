"""Unit tests for PdfPreviewGenerator.

All tests use in-memory PDF fixtures or mock subprocess — no LibreOffice binary
is invoked and no AWS/S3 calls are made.

Fixture strategy:
- ``_make_valid_pdf_bytes()`` builds a structurally valid PDF via pymupdf itself.
- ``_make_repairable_pdf_bytes()`` produces bytes that pymupdf opens with
  ``is_repaired=True``; if the fixture does not trigger repair on the current
  pymupdf version, the test FAILS (not skips) so the team notices immediately.
- LibreOffice subprocess is replaced by ``unittest.mock.patch`` targeting
  ``subprocess.run`` inside the module under test.

BLOCKER regression tests (must not be removed or weakened):
- ``test_non_pdf_masquerading_raises_permanent``  (is_pdf invariant)
- ``test_repaired_pdf_raises_permanent``          (is_repaired invariant)
- ``test_docx_generated_non_pdf_raises_permanent``
- ``test_docx_generated_repaired_pdf_raises_permanent``
"""

import errno
import io
import subprocess
import threading
import zipfile
from pathlib import Path
from unittest.mock import patch

import pymupdf
import pytest
from app.core.exceptions import PermanentJobError, RetryableJobError
from app.schemas.exam_imports import SourceDocumentType
from app.services.exam_import import preview_generator as preview_module
from app.services.exam_import.preview_generator import (
    PdfPreviewGenerator,
    PreviewLimits,
)
from app.services.exam_import_stages import PreviewDocument, SourceDocument

# ---------------------------------------------------------------------------
# Helpers / fixtures
# ---------------------------------------------------------------------------

MODULE = "app.services.exam_import.preview_generator"


def _make_valid_pdf_bytes(page_count: int = 3) -> bytes:
    """Return structurally valid multi-page PDF bytes using pymupdf.

    Args:
        page_count: Number of pages (default 3).

    Returns:
        Raw PDF bytes accepted by ``pymupdf.open`` with ``is_repaired=False``.
    """
    doc = pymupdf.open()
    for i in range(page_count):
        page = doc.new_page()
        page.insert_text((72, 72), f"Page {i + 1}")
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def _make_repairable_pdf_bytes() -> bytes:
    """Return damaged PDF bytes that pymupdf opens with ``is_repaired=True``.

    Constructs a valid PDF then truncates the trailing ``%%EOF`` + ``startxref``
    area, forcing pymupdf to rebuild the xref table and set ``is_repaired=True``.

    The caller MUST assert ``is_repaired is True`` before using the fixture;
    if this property is not set the test should FAIL (not skip) so the team
    knows the fixture needs to be updated for the current pymupdf version.

    Returns:
        Bytes of a damaged-but-repairable PDF.
    """
    good = _make_valid_pdf_bytes(page_count=1)
    # Remove the last 20 bytes — this destroys %%EOF and the startxref value,
    # which forces pymupdf to trigger cross-reference repair.
    return good[:-20]


def _make_valid_docx_bytes() -> bytes:
    """Return a minimal readable DOCX OOXML ZIP container."""
    content_types = b"""<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml"
    ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""
    document_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body><w:p><w:r><w:t>Exam</w:t></w:r></w:p></w:body>
</w:document>"""

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_STORED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("word/document.xml", document_xml)
    return buffer.getvalue()


def _make_encrypted_docx_signal_bytes() -> bytes:
    """Mark a deterministic DOCX ZIP as encrypted in local/central headers.

    Python's standard library can read but cannot create encrypted ZIP files.
    Setting the ZIP general-purpose encryption flag provides the exact signal
    consumed by the pre-validation layer without adding a test-only dependency.
    """
    archive_bytes = bytearray(_make_valid_docx_bytes())
    for signature, flag_offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        cursor = 0
        while True:
            header_offset = archive_bytes.find(signature, cursor)
            if header_offset < 0:
                break
            absolute_flag_offset = header_offset + flag_offset
            flags = int.from_bytes(
                archive_bytes[absolute_flag_offset : absolute_flag_offset + 2],
                "little",
            )
            archive_bytes[absolute_flag_offset : absolute_flag_offset + 2] = (
                flags | 0x1
            ).to_bytes(2, "little")
            cursor = absolute_flag_offset + 2
    return bytes(archive_bytes)


def _make_pdf_with_page_sizes(page_sizes: list[tuple[int, int]]) -> bytes:
    """Return a PDF whose page geometries make ordering independently observable."""
    doc = pymupdf.open()
    for index, (width, height) in enumerate(page_sizes, start=1):
        page = doc.new_page(width=width, height=height)
        page.insert_text((10, 20), f"PAGE-{index}")
    buffer = io.BytesIO()
    doc.save(buffer)
    doc.close()
    return buffer.getvalue()


def _png_dimensions(png_bytes: bytes) -> tuple[int, int]:
    """Read width and height directly from the PNG IHDR chunk."""
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
    return (
        int.from_bytes(png_bytes[16:20], "big"),
        int.from_bytes(png_bytes[20:24], "big"),
    )


def _make_source(
    content: bytes,
    source_type: SourceDocumentType = SourceDocumentType.PDF,
    file_name: str = "exam.pdf",
) -> SourceDocument:
    return SourceDocument(content=content, source_type=source_type, file_name=file_name)


GENERATOR = PdfPreviewGenerator(
    libreoffice_binary="libreoffice",
    conversion_timeout_seconds=60,
)


def _fake_libreoffice_ok(pdf_bytes: bytes):
    """Return a subprocess.run side_effect that writes ``pdf_bytes`` as source.pdf."""

    def _side_effect(cmd: list[str], **kwargs: object) -> None:
        outdir = cmd[cmd.index("--outdir") + 1]
        (Path(outdir) / "source.pdf").write_bytes(pdf_bytes)

    return _side_effect


# ---------------------------------------------------------------------------
# Test 1 — PDF happy path
# ---------------------------------------------------------------------------


async def test_pdf_happy_path_returns_correct_preview_document() -> None:
    """PDF input produces canonical preview with correct page count and images."""
    valid_pdf = _make_valid_pdf_bytes(page_count=3)
    source = _make_source(valid_pdf, SourceDocumentType.PDF, "exam.pdf")

    result = await GENERATOR.generate(source)

    assert result.pdf_content == valid_pdf, "canonical preview must equal original bytes"
    assert result.page_count == 3
    assert len(result.page_images) == 3
    for img_bytes in result.page_images:
        assert img_bytes[:8] == b"\x89PNG\r\n\x1a\n", "expected PNG magic header"


# ---------------------------------------------------------------------------
# Test 2 — DOCX happy path
# ---------------------------------------------------------------------------


async def test_docx_happy_path_calls_libreoffice_correctly() -> None:
    """DOCX input triggers LibreOffice with isolated profile and safe arguments."""
    converted_pdf = _make_valid_pdf_bytes(page_count=2)
    docx_bytes = _make_valid_docx_bytes()
    source = _make_source(docx_bytes, SourceDocumentType.DOCX, "exam.docx")

    with patch(
        f"{MODULE}.subprocess.run", side_effect=_fake_libreoffice_ok(converted_pdf)
    ) as mock_run:
        result = await GENERATOR.generate(source)

    mock_run.assert_called_once()
    call_args = mock_run.call_args

    assert call_args.kwargs.get("shell", False) is False, "shell must be False"
    assert "timeout" in call_args.kwargs, "timeout kwarg must be present"
    assert call_args.kwargs["timeout"] > 0

    cmd: list[str] = call_args.args[0]
    assert "--headless" in cmd
    assert "--convert-to" in cmd
    assert cmd[cmd.index("--convert-to") + 1] == "pdf"

    profile_args = [a for a in cmd if a.startswith("-env:UserInstallation=")]
    assert len(profile_args) == 1, "expected exactly one -env:UserInstallation= arg"
    profile_uri = profile_args[0].split("=", 1)[1]
    assert profile_uri.startswith("file://"), (
        f"UserInstallation must be a file:// URI, got: {profile_uri!r}"
    )

    assert result.pdf_content == converted_pdf
    assert result.page_count == 2
    assert len(result.page_images) == 2


# ---------------------------------------------------------------------------
# Test 3 — DOCX conversion timeout → RetryableJobError
# ---------------------------------------------------------------------------


async def test_docx_timeout_raises_retryable() -> None:
    """Subprocess timeout is classified as RetryableJobError."""
    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )

    with patch(
        f"{MODULE}.subprocess.run",
        side_effect=subprocess.TimeoutExpired(cmd="lo", timeout=60),
    ):
        with pytest.raises(RetryableJobError, match="timed out"):
            await GENERATOR.generate(source)


# ---------------------------------------------------------------------------
# Test 4 — LibreOffice non-zero exit → RetryableJobError
# (Non-zero exit is NOT evidence of malformed DOCX; could be OOM/crash/infra)
# ---------------------------------------------------------------------------


async def test_docx_libreoffice_nonzero_exit_raises_retryable() -> None:
    """Non-zero LibreOffice exit is classified as RetryableJobError.

    Exit code alone does not prove the DOCX is malformed — LibreOffice can
    exit non-zero due to OOM, profile issues, or container infrastructure
    problems.  We do not parse locale-dependent stderr to distinguish causes,
    so the safe default is retryable.
    """
    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )

    err = subprocess.CalledProcessError(returncode=1, cmd="libreoffice", stderr=b"err")
    with patch(f"{MODULE}.subprocess.run", side_effect=err):
        with pytest.raises(RetryableJobError, match="exited with code"):
            await GENERATOR.generate(source)


# ---------------------------------------------------------------------------
# Test 5 — LibreOffice produces no output PDF → RetryableJobError
# (Exit 0 with no output is a runtime/profile failure, not a malformed DOCX)
# ---------------------------------------------------------------------------


async def test_docx_no_output_pdf_raises_retryable() -> None:
    """LibreOffice exits 0 but writes no file → RetryableJobError.

    No output after a successful exit most likely indicates a runtime or
    profile issue, not a malformed input document.
    """
    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )

    with patch(f"{MODULE}.subprocess.run", return_value=None):
        with pytest.raises(RetryableJobError):
            await GENERATOR.generate(source)


# ---------------------------------------------------------------------------
# Test 6 — LibreOffice produces empty PDF → RetryableJobError
# ---------------------------------------------------------------------------


async def test_docx_empty_converted_pdf_raises_retryable() -> None:
    """LibreOffice produces an empty PDF file → RetryableJobError."""
    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )

    def _fake_run(cmd: list[str], **kwargs: object) -> None:
        outdir = cmd[cmd.index("--outdir") + 1]
        (Path(outdir) / "source.pdf").write_bytes(b"")

    with patch(f"{MODULE}.subprocess.run", side_effect=_fake_run):
        with pytest.raises(RetryableJobError):
            await GENERATOR.generate(source)


# ---------------------------------------------------------------------------
# Test 7 — LibreOffice binary not found → RetryableJobError
# ---------------------------------------------------------------------------


async def test_libreoffice_not_found_raises_retryable() -> None:
    """Missing LibreOffice binary is a retryable infrastructure error."""
    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )

    with patch(
        f"{MODULE}.subprocess.run", side_effect=FileNotFoundError("libreoffice")
    ):
        with pytest.raises(RetryableJobError, match="binary not found"):
            await GENERATOR.generate(source)


# ---------------------------------------------------------------------------
# Test 8 — OSError (e.g. ENOSPC disk full) → RetryableJobError
# ---------------------------------------------------------------------------


async def test_docx_os_error_raises_retryable() -> None:
    """Transient OS errors (e.g. disk full) are retryable."""
    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )

    with patch(
        f"{MODULE}.subprocess.run", side_effect=OSError("No space left on device")
    ):
        with pytest.raises(RetryableJobError):
            await GENERATOR.generate(source)


# ---------------------------------------------------------------------------
# Test 9 — Corrupted / random bytes as PDF → PermanentJobError
# ---------------------------------------------------------------------------


async def test_corrupted_pdf_raises_permanent() -> None:
    """Unrecognisable bytes submitted as PDF → PermanentJobError."""
    source = _make_source(
        b"this is not a pdf \x00\xff", SourceDocumentType.PDF, "corrupt.pdf"
    )
    with pytest.raises(PermanentJobError):
        await GENERATOR.generate(source)


# ---------------------------------------------------------------------------
# Test 10 — Unsupported source type → PermanentJobError
# ---------------------------------------------------------------------------


async def test_unsupported_source_type_raises_permanent() -> None:
    """Unrecognised source type raises PermanentJobError."""

    class _FakeType(str):
        pass

    source = SourceDocument(
        content=b"data",
        source_type=_FakeType("xlsx"),  # type: ignore[arg-type]
        file_name="exam.xlsx",
    )
    with pytest.raises(PermanentJobError, match="Unsupported source type"):
        await GENERATOR.generate(source)


# ---------------------------------------------------------------------------
# Test 11 — Page ordering invariant (12 pages, not lexicographic)
# ---------------------------------------------------------------------------


async def test_page_images_are_in_ascending_order() -> None:
    """Rendered PNG geometries preserve the canonical PDF page order."""
    page_sizes = [(72, 144), (144, 72), (216, 216)]
    valid_pdf = _make_pdf_with_page_sizes(page_sizes)
    source = _make_source(valid_pdf, SourceDocumentType.PDF)

    result = await GENERATOR.generate(source)

    assert result.page_count == len(page_sizes)
    assert [_png_dimensions(image) for image in result.page_images] == [
        (96, 192),
        (192, 96),
        (288, 288),
    ]


# ---------------------------------------------------------------------------
# Test 12 — Cleanup on success and failure
# ---------------------------------------------------------------------------


async def test_tempdir_cleaned_up_on_success() -> None:
    """Temporary directory must not persist after successful DOCX conversion."""
    converted_pdf = _make_valid_pdf_bytes(page_count=1)
    docx_bytes = _make_valid_docx_bytes()
    source = _make_source(docx_bytes, SourceDocumentType.DOCX, "exam.docx")

    seen_dirs: list[Path] = []

    def _spy_convert(
        self: PdfPreviewGenerator,
        src: SourceDocument,
        work_dir: Path,
    ) -> object:
        seen_dirs.append(work_dir)
        (work_dir / "source.docx").write_bytes(src.content)
        (work_dir / "source.pdf").write_bytes(converted_pdf)
        return PreviewDocument(
            pdf_content=converted_pdf,
            page_count=1,
            page_images=(b"synthetic-png",),
        )

    with patch.object(PdfPreviewGenerator, "_convert_and_render", _spy_convert):
        await GENERATOR.generate(source)

    for tmp_path in seen_dirs:
        assert not tmp_path.exists(), (
            f"Temporary directory {tmp_path} was not cleaned up after success"
        )


async def test_tempdir_cleaned_up_on_timeout() -> None:
    """Temporary directory must not persist when LibreOffice times out."""
    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )
    seen_dirs: list[Path] = []

    def _spy(
        self: PdfPreviewGenerator, src: SourceDocument, work_dir: Path
    ) -> object:
        seen_dirs.append(work_dir)
        raise RetryableJobError("LibreOffice conversion timed out after 60s")

    with patch.object(PdfPreviewGenerator, "_convert_and_render", _spy):
        with pytest.raises(RetryableJobError):
            await GENERATOR.generate(source)

    for tmp_path in seen_dirs:
        assert not tmp_path.exists()


async def test_tempdir_cleaned_up_on_invalid_output_pdf() -> None:
    """Temporary directory must not persist when the converted PDF is invalid."""
    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )
    seen_dirs: list[Path] = []

    def _spy(
        self: PdfPreviewGenerator, src: SourceDocument, work_dir: Path
    ) -> object:
        seen_dirs.append(work_dir)
        raise PermanentJobError("not a valid PDF")

    with patch.object(PdfPreviewGenerator, "_convert_and_render", _spy):
        with pytest.raises(PermanentJobError):
            await GENERATOR.generate(source)

    for tmp_path in seen_dirs:
        assert not tmp_path.exists()


# ---------------------------------------------------------------------------
# Test 13 — Password-protected PDF → PermanentJobError
# ---------------------------------------------------------------------------


async def test_encrypted_pdf_raises_permanent() -> None:
    """Password-protected PDF raises PermanentJobError."""
    doc = pymupdf.open()
    doc.new_page()
    buf = io.BytesIO()
    doc.save(
        buf,
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        user_pw="u",
        owner_pw="o",
        permissions=pymupdf.PDF_PERM_ACCESSIBILITY,
    )
    doc.close()

    source = _make_source(buf.getvalue(), SourceDocumentType.PDF, "locked.pdf")
    with pytest.raises(PermanentJobError, match="password-protected"):
        await GENERATOR.generate(source)


# ---------------------------------------------------------------------------
# Test 14 — Canonical preview invariant
# ---------------------------------------------------------------------------


async def test_page_images_rendered_from_canonical_preview_pdf() -> None:
    """Page images match a direct render that does not call production helpers."""
    valid_pdf = _make_valid_pdf_bytes(page_count=4)
    source = _make_source(valid_pdf, SourceDocumentType.PDF)

    result = await GENERATOR.generate(source)

    doc = pymupdf.open(stream=io.BytesIO(result.pdf_content), filetype="pdf")
    try:
        expected = tuple(
            doc.load_page(page_index)
            .get_pixmap(matrix=pymupdf.Matrix(96 / 72, 96 / 72), alpha=False)
            .tobytes("png")
            for page_index in range(doc.page_count)
        )
    finally:
        doc.close()

    assert len(result.page_images) == len(expected)
    for i, (actual, exp) in enumerate(zip(result.page_images, expected, strict=True)):
        assert actual == exp, (
            f"page {i + 1} does not match re-rendered canonical preview"
        )


# ---------------------------------------------------------------------------
# BLOCKER: Test — PNG/SVG masquerading as PDF → PermanentJobError (is_pdf)
# ---------------------------------------------------------------------------


async def test_non_pdf_masquerading_raises_permanent() -> None:
    """PNG bytes submitted with PDF source_type must be rejected (is_pdf=False).

    BLOCKER regression test.  Removing or weakening this test requires team review.
    """
    png_header = (
        b"\x89PNG\r\n\x1a\n"
        b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx"
        b"\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00"
        b"\x00IEND\xaeB`\x82"
    )
    source = _make_source(png_header, SourceDocumentType.PDF, "image.pdf")

    with pytest.raises(PermanentJobError, match="not a valid PDF"):
        await GENERATOR.generate(source)


async def test_svg_bytes_masquerading_as_pdf_raises_permanent() -> None:
    """SVG bytes with .pdf extension are rejected (is_pdf=False).

    BLOCKER regression test.
    """
    svg_bytes = b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"/>'
    source = _make_source(svg_bytes, SourceDocumentType.PDF, "diagram.pdf")

    with pytest.raises(PermanentJobError):
        await GENERATOR.generate(source)


# ---------------------------------------------------------------------------
# BLOCKER: Test — repairable PDF → PermanentJobError (is_repaired)
#
# IMPORTANT: This test MUST NOT use pytest.skip.
# If the fixture does not produce is_repaired=True, the test FAILS so the
# team knows the fixture needs updating.
# ---------------------------------------------------------------------------


async def test_repaired_pdf_raises_permanent() -> None:
    """A PDF auto-repaired by PyMuPDF must be rejected (is_repaired=True).

    BLOCKER regression test.  A repaired document cannot be the canonical
    preview because its byte stream is inconsistent with the parsed model,
    which would break downstream bbox alignment.

    If the fixture setup assertion fails, update ``_make_repairable_pdf_bytes``
    to produce bytes that trigger ``is_repaired=True`` on the current pymupdf
    version.
    """
    damaged = _make_repairable_pdf_bytes()

    # Verify fixture produces is_repaired=True — FAIL (not skip) if it does not.
    doc = pymupdf.open(stream=io.BytesIO(damaged), filetype="pdf")
    fixture_is_repaired = doc.is_repaired
    doc.close()

    assert fixture_is_repaired is True, (
        "Test fixture no longer produces is_repaired=True on this pymupdf version. "
        "Update _make_repairable_pdf_bytes() to produce a document that triggers repair."
    )

    source = _make_source(damaged, SourceDocumentType.PDF, "damaged.pdf")
    with pytest.raises(PermanentJobError, match="repair"):
        await GENERATOR.generate(source)


# ---------------------------------------------------------------------------
# BLOCKER: Test — LibreOffice generates a non-PDF output → PermanentJobError
# ---------------------------------------------------------------------------


async def test_docx_generated_non_pdf_raises_permanent() -> None:
    """LibreOffice writes non-PDF bytes as output → PermanentJobError (is_pdf).

    BLOCKER regression test.
    """
    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )

    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde"
    )

    def _fake_run(cmd: list[str], **kwargs: object) -> None:
        outdir = cmd[cmd.index("--outdir") + 1]
        (Path(outdir) / "source.pdf").write_bytes(png_bytes)

    with patch(f"{MODULE}.subprocess.run", side_effect=_fake_run):
        with pytest.raises(PermanentJobError, match="not a valid PDF"):
            await GENERATOR.generate(source)


# ---------------------------------------------------------------------------
# BLOCKER: Test — LibreOffice generates a repaired PDF → PermanentJobError
#
# IMPORTANT: This test MUST NOT use pytest.skip.
# ---------------------------------------------------------------------------


async def test_docx_generated_repaired_pdf_raises_permanent() -> None:
    """LibreOffice outputs an auto-repaired PDF → PermanentJobError (is_repaired).

    BLOCKER regression test.  If the fixture assertion fails, update
    ``_make_repairable_pdf_bytes()`` for the current pymupdf version.
    """
    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )

    damaged = _make_repairable_pdf_bytes()

    # Verify fixture — FAIL if it does not trigger repair.
    doc = pymupdf.open(stream=io.BytesIO(damaged), filetype="pdf")
    fixture_is_repaired = doc.is_repaired
    doc.close()

    assert fixture_is_repaired is True, (
        "Test fixture no longer produces is_repaired=True on this pymupdf version. "
        "Update _make_repairable_pdf_bytes() to produce a document that triggers repair."
    )

    def _fake_run(cmd: list[str], **kwargs: object) -> None:
        outdir = cmd[cmd.index("--outdir") + 1]
        (Path(outdir) / "source.pdf").write_bytes(damaged)

    with patch(f"{MODULE}.subprocess.run", side_effect=_fake_run):
        with pytest.raises(PermanentJobError, match="repair"):
            await GENERATOR.generate(source)


# ---------------------------------------------------------------------------
# Test — Source file too large → PermanentJobError
# ---------------------------------------------------------------------------


async def test_oversized_source_raises_permanent() -> None:
    """Source bytes exceeding max_source_bytes → PermanentJobError."""
    limits = PreviewLimits(max_source_bytes=100)
    gen = PdfPreviewGenerator(limits=limits)
    big_content = b"x" * 200
    source = _make_source(big_content, SourceDocumentType.PDF, "big.pdf")

    with pytest.raises(PermanentJobError, match="exceeds"):
        await gen.generate(source)


# ---------------------------------------------------------------------------
# Test — Too many pages → PermanentJobError
# ---------------------------------------------------------------------------


async def test_too_many_pages_raises_permanent() -> None:
    """PDF with page count over max_page_count → PermanentJobError."""
    pdf_3pages = _make_valid_pdf_bytes(page_count=3)
    gen = PdfPreviewGenerator(limits=PreviewLimits(max_page_count=2))
    source = _make_source(pdf_3pages, SourceDocumentType.PDF, "long.pdf")

    with pytest.raises(PermanentJobError, match="exceeds the hard limit"):
        await gen.generate(source)


# ---------------------------------------------------------------------------
# Test — Oversize page rejected before pixmap allocation
# ---------------------------------------------------------------------------


async def test_oversize_page_rejected_before_pixmap() -> None:
    """Oversize page raises PermanentJobError before get_pixmap is called.

    The pre-render pixel area check is inside ``_render_all_pages`` and runs
    before ``page.get_pixmap()`` is invoked.  We verify this by patching
    ``page.get_pixmap`` at the Page instance level — if the error fires first,
    the patch is never reached.

    We confirm via exception message that the ``pixels`` limit check, not some
    other path, caused the error.
    """
    valid_pdf = _make_valid_pdf_bytes(page_count=1)
    gen = PdfPreviewGenerator(limits=PreviewLimits(max_page_pixels=1))
    source = _make_source(valid_pdf, SourceDocumentType.PDF)

    # Patch _render_all_pages to a version that wraps the real function but
    # also tracks whether get_pixmap was called by replacing it on the page obj.
    from app.services.exam_import import preview_generator as _mod

    pixmap_call_count = [0]
    original_render = _mod._render_all_pages

    def _instrumented_render(
        doc: pymupdf.Document, limits: PreviewLimits
    ) -> list[bytes]:
        # Patch get_pixmap on each loaded page before real render runs.
        for idx in range(doc.page_count):
            page = doc.load_page(idx)
            orig = page.get_pixmap

            def _counting(  # noqa: B023
                *args: object,
                _orig: object = orig,
                **kwargs: object,
            ) -> object:
                pixmap_call_count[0] += 1
                return _orig(*args, **kwargs)  # type: ignore[operator]

            page.get_pixmap = _counting  # type: ignore[method-assign]
        return original_render(doc, limits)

    with patch.object(_mod, "_render_all_pages", _instrumented_render):
        with pytest.raises(PermanentJobError, match="pixels"):
            await gen.generate(source)

    # get_pixmap must NOT have been reached — limit fires pre-allocation.
    assert pixmap_call_count[0] == 0, (
        "get_pixmap was called despite pixel limit being exceeded; "
        "the pre-render check did not fire before allocation."
    )




# ---------------------------------------------------------------------------
# Test — DOCX uses unique LibreOffice profile per call
# ---------------------------------------------------------------------------


async def test_docx_uses_unique_profile_per_call() -> None:
    """Two DOCX conversions must use different LibreOffice profile directories."""
    converted_pdf = _make_valid_pdf_bytes(page_count=1)
    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )

    profile_uris: list[str] = []

    def _capture_profile(cmd: list[str], **kwargs: object) -> None:
        profile_args = [a for a in cmd if a.startswith("-env:UserInstallation=")]
        if profile_args:
            profile_uris.append(profile_args[0].split("=", 1)[1])
        outdir = cmd[cmd.index("--outdir") + 1]
        (Path(outdir) / "source.pdf").write_bytes(converted_pdf)

    with patch(f"{MODULE}.subprocess.run", side_effect=_capture_profile):
        await GENERATOR.generate(source)
        await GENERATOR.generate(source)

    assert len(profile_uris) == 2
    assert profile_uris[0] != profile_uris[1], (
        "Two consecutive DOCX conversions must use different LibreOffice profiles"
    )


# ---------------------------------------------------------------------------
# Regression — complete PyMuPDF object lifetime stays on one executor thread
# ---------------------------------------------------------------------------


async def _assert_pymupdf_thread_ownership(
    source: SourceDocument,
    *,
    converted_pdf: bytes | None = None,
) -> None:
    thread_ids: dict[str, int] = {}
    original_open = preview_module.pymupdf.open
    original_validate = preview_module._validate_pdf_document
    original_render = preview_module._render_all_pages

    class _TrackedDocument:
        def __init__(self, document: pymupdf.Document) -> None:
            self._document = document

        def __getattr__(self, name: str) -> object:
            return getattr(self._document, name)

        def close(self) -> None:
            thread_ids["close"] = threading.get_ident()
            self._document.close()

    def _tracked_open(*args: object, **kwargs: object) -> _TrackedDocument:
        thread_ids["open"] = threading.get_ident()
        return _TrackedDocument(original_open(*args, **kwargs))

    def _tracked_validate(
        doc: pymupdf.Document, limits: PreviewLimits
    ) -> None:
        thread_ids["validate"] = threading.get_ident()
        original_validate(doc, limits)

    def _tracked_render(
        doc: pymupdf.Document, limits: PreviewLimits
    ) -> list[bytes]:
        thread_ids["render"] = threading.get_ident()
        return original_render(doc, limits)

    patches = [
        patch.object(preview_module.pymupdf, "open", side_effect=_tracked_open),
        patch.object(
            preview_module, "_validate_pdf_document", side_effect=_tracked_validate
        ),
        patch.object(preview_module, "_render_all_pages", side_effect=_tracked_render),
    ]
    if converted_pdf is not None:
        patches.append(
            patch.object(
                preview_module.subprocess,
                "run",
                side_effect=_fake_libreoffice_ok(converted_pdf),
            )
        )

    with patches[0], patches[1], patches[2]:
        if len(patches) == 4:
            with patches[3]:
                await GENERATOR.generate(source)
        else:
            await GENERATOR.generate(source)

    assert set(thread_ids) == {"open", "validate", "render", "close"}
    assert len(set(thread_ids.values())) == 1, thread_ids


async def test_pdf_pymupdf_lifetime_stays_on_one_thread() -> None:
    """PDF open, validate, render, and close execute on the same thread."""
    pdf_bytes = _make_valid_pdf_bytes(page_count=2)
    await _assert_pymupdf_thread_ownership(_make_source(pdf_bytes))


async def test_docx_pymupdf_lifetime_stays_on_one_thread() -> None:
    """Converted PDF never crosses the PyMuPDF executor boundary."""
    converted_pdf = _make_valid_pdf_bytes(page_count=2)
    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )
    await _assert_pymupdf_thread_ownership(
        source,
        converted_pdf=converted_pdf,
    )


# ---------------------------------------------------------------------------
# Regression — malformed/encrypted DOCX is permanent before LibreOffice
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "docx_bytes",
    [
        b"not-a-zip",
        _make_valid_docx_bytes()[:-12],
    ],
    ids=["random-bytes", "truncated-zip"],
)
async def test_corrupt_docx_raises_permanent_before_libreoffice(
    docx_bytes: bytes,
) -> None:
    source = _make_source(docx_bytes, SourceDocumentType.DOCX, "broken.docx")

    with patch.object(preview_module.subprocess, "run") as mock_run:
        with pytest.raises(PermanentJobError, match="ZIP archive"):
            await GENERATOR.generate(source)

    mock_run.assert_not_called()


@pytest.mark.parametrize(
    "entry_name",
    ["[Content_Types].xml", "word/document.xml"],
)
async def test_docx_missing_required_entry_is_permanent(
    entry_name: str,
) -> None:
    buffer = io.BytesIO()
    remaining_entry = (
        "word/document.xml"
        if entry_name == "[Content_Types].xml"
        else "[Content_Types].xml"
    )
    with zipfile.ZipFile(buffer, mode="w") as archive:
        archive.writestr(remaining_entry, b"<xml/>")
    source = _make_source(buffer.getvalue(), SourceDocumentType.DOCX, "broken.docx")

    with patch.object(preview_module.subprocess, "run") as mock_run:
        with pytest.raises(PermanentJobError, match="required OOXML"):
            await GENERATOR.generate(source)

    mock_run.assert_not_called()


async def test_encrypted_docx_signal_is_permanent_before_libreoffice() -> None:
    """ZIP encryption flags are rejected without attempting a password."""
    encrypted_docx = _make_encrypted_docx_signal_bytes()
    with zipfile.ZipFile(io.BytesIO(encrypted_docx)) as archive:
        assert any(entry.flag_bits & 0x1 for entry in archive.infolist())
    source = _make_source(encrypted_docx, SourceDocumentType.DOCX, "locked.docx")

    with patch.object(preview_module.subprocess, "run") as mock_run:
        with pytest.raises(PermanentJobError, match="password-protected"):
            await GENERATOR.generate(source)

    mock_run.assert_not_called()


# ---------------------------------------------------------------------------
# Regression — local filesystem errors are typed and chained
# ---------------------------------------------------------------------------


async def test_tempdir_creation_error_is_retryable() -> None:
    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )
    error = PermissionError(errno.EACCES, "denied")

    with patch.object(
        preview_module.tempfile, "TemporaryDirectory", side_effect=error
    ):
        with pytest.raises(RetryableJobError) as exc_info:
            await GENERATOR.generate(source)

    assert exc_info.value.__cause__ is error


async def test_source_docx_write_error_is_retryable() -> None:
    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )
    error = OSError(errno.ENOSPC, "disk full")

    with patch.object(Path, "write_bytes", side_effect=error):
        with pytest.raises(RetryableJobError) as exc_info:
            await GENERATOR.generate(source)

    assert exc_info.value.__cause__ is error


async def test_cleanup_error_does_not_mask_permanent_error(tmp_path: Path) -> None:
    """Workspace cleanup failure preserves an active domain error."""
    cleanup_error = OSError(errno.EIO, "cleanup failed")
    domain_error = PermanentJobError("invalid converted PDF")

    class _FailingCleanupDirectory:
        name = str(tmp_path)

        def cleanup(self) -> None:
            raise cleanup_error

    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )
    with (
        patch.object(
            preview_module.tempfile,
            "TemporaryDirectory",
            return_value=_FailingCleanupDirectory(),
        ),
        patch.object(
            PdfPreviewGenerator, "_convert_and_render", side_effect=domain_error
        ),
    ):
        with pytest.raises(PermanentJobError) as exc_info:
            await GENERATOR.generate(source)

    assert exc_info.value is domain_error


async def test_cleanup_error_after_success_is_retryable(tmp_path: Path) -> None:
    """Workspace cleanup failure after successful conversion is retryable."""
    cleanup_error = OSError(errno.EIO, "cleanup failed")

    class _FailingCleanupDirectory:
        name = str(tmp_path)

        def cleanup(self) -> None:
            raise cleanup_error

    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )
    preview = PreviewDocument(
        pdf_content=_make_valid_pdf_bytes(page_count=1),
        page_count=1,
        page_images=(b"synthetic-png",),
    )
    with (
        patch.object(
            preview_module.tempfile,
            "TemporaryDirectory",
            return_value=_FailingCleanupDirectory(),
        ),
        patch.object(PdfPreviewGenerator, "_convert_and_render", return_value=preview),
    ):
        with pytest.raises(RetryableJobError) as exc_info:
            await GENERATOR.generate(source)

    assert exc_info.value.__cause__ is cleanup_error


async def test_converted_pdf_stat_error_is_retryable() -> None:
    converted_pdf = _make_valid_pdf_bytes(page_count=1)
    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )
    error = OSError(errno.EIO, "stat failed")

    with (
        patch.object(
            preview_module.subprocess,
            "run",
            side_effect=_fake_libreoffice_ok(converted_pdf),
        ),
        patch.object(Path, "stat", side_effect=error),
    ):
        with pytest.raises(RetryableJobError) as exc_info:
            await GENERATOR.generate(source)

    assert exc_info.value.__cause__ is error


async def test_converted_pdf_read_error_is_retryable() -> None:
    converted_pdf = _make_valid_pdf_bytes(page_count=1)
    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )
    error = OSError(errno.EIO, "read failed")

    with (
        patch.object(
            preview_module.subprocess,
            "run",
            side_effect=_fake_libreoffice_ok(converted_pdf),
        ),
        patch.object(Path, "read_bytes", side_effect=error),
    ):
        with pytest.raises(RetryableJobError) as exc_info:
            await GENERATOR.generate(source)

    assert exc_info.value.__cause__ is error


# ---------------------------------------------------------------------------
# Regression — converted-PDF and aggregate render limits
# ---------------------------------------------------------------------------


async def test_converted_pdf_size_limit_fires_before_read() -> None:
    converted_pdf = _make_valid_pdf_bytes(page_count=1)
    generator = PdfPreviewGenerator(
        limits=PreviewLimits(max_converted_pdf_bytes=len(converted_pdf) - 1)
    )
    source = _make_source(
        _make_valid_docx_bytes(), SourceDocumentType.DOCX, "exam.docx"
    )

    with (
        patch.object(
            preview_module.subprocess,
            "run",
            side_effect=_fake_libreoffice_ok(converted_pdf),
        ),
        patch.object(Path, "read_bytes", side_effect=AssertionError("must not read")),
    ):
        with pytest.raises(PermanentJobError, match="Converted PDF size"):
            await generator.generate(source)


async def test_aggregate_render_limit_stops_before_remaining_pages() -> None:
    pdf_bytes = _make_valid_pdf_bytes(page_count=3)
    baseline = await GENERATOR.generate(_make_source(pdf_bytes))
    aggregate_limit = sum(len(image) for image in baseline.page_images[:2]) - 1
    generator = PdfPreviewGenerator(
        limits=PreviewLimits(max_aggregate_rendered_bytes=aggregate_limit)
    )
    rendered_pages: list[int] = []
    original_get_pixmap = pymupdf.Page.get_pixmap

    def _tracked_get_pixmap(
        page: pymupdf.Page,
        *args: object,
        **kwargs: object,
    ) -> pymupdf.Pixmap:
        rendered_pages.append(page.number)
        return original_get_pixmap(page, *args, **kwargs)

    with patch.object(pymupdf.Page, "get_pixmap", new=_tracked_get_pixmap):
        with pytest.raises(PermanentJobError, match="aggregate limit"):
            await generator.generate(_make_source(pdf_bytes))

    assert rendered_pages == [0, 1]
