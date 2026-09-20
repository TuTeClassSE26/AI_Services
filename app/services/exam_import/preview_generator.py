"""Generate canonical PDF preview and per-page images for exam import jobs.

PDF input is used directly as the canonical preview without content modification.
DOCX input is converted to PDF via LibreOffice headless, then the resulting PDF
becomes the canonical preview.  All downstream bounding boxes (Azure, Pix2Tex)
refer to the canonical preview PDF produced here.

Security notes:
- LibreOffice is invoked with ``shell=False``; no user-supplied filename is
  interpolated into the command vector.
- Each conversion runs in an isolated ``tempfile.TemporaryDirectory`` that is
  cleaned up unconditionally via the context-manager ``finally`` path.
- LibreOffice receives a per-job ``-env:UserInstallation=`` profile URI so
  concurrent jobs cannot share or corrupt each other's LibreOffice profile.
- The original file bytes are never overwritten.
- ``source.file_name`` is never logged directly; only its length is logged to
  prevent CR/LF log-forging and PII leakage.

Concurrency:
- PyMuPDF is intentionally serialized because its docs do not support
  multithreaded use.  All pymupdf.open / page.get_pixmap / Document operations
  run through ``_PYMUPDF_EXECUTOR`` (max_workers=1).  No pymupdf call bypasses
  this executor.
"""

import asyncio
import concurrent.futures
import io
import logging
import subprocess
import tempfile
import time
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pymupdf  # PyMuPDF ≥ 1.24 ships as `pymupdf`; `fitz` is an alias

from app.core.exceptions import PermanentJobError, RetryableJobError
from app.schemas.exam_imports import SourceDocumentType
from app.services.exam_import_stages import PreviewDocument, SourceDocument

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level constants
# ---------------------------------------------------------------------------

_DEFAULT_LIBREOFFICE_BINARY = "libreoffice"
_DEFAULT_CONVERSION_TIMEOUT_SECONDS = 120
_REQUIRED_DOCX_ENTRIES = frozenset({"[Content_Types].xml", "word/document.xml"})

# TODO(benchmark): Evaluate 96 / 150 / 200 DPI trade-offs once resource limits
# are tuned with real Azure extraction results.  96 DPI is kept as the
# conservative default to stay within the aggregate-bytes limit for large docs.
_RENDER_DPI = 96
_RENDER_MATRIX = pymupdf.Matrix(_RENDER_DPI / 72, _RENDER_DPI / 72)

# PyMuPDF is intentionally serialized because its docs do not support
# multithreaded use.  All pymupdf.open / page.get_pixmap / Document operations
# must run through this executor.  max_workers=1 guarantees serialization.
_PYMUPDF_EXECUTOR: concurrent.futures.ThreadPoolExecutor = (
    concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="pymupdf")
)


# ---------------------------------------------------------------------------
# Resource-limit configuration
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PreviewLimits:
    """Hard limits enforced before and during preview generation.

    Exceeding any limit raises ``PermanentJobError`` — the document is too
    large or complex for this service tier and retrying will not help.

    Args:
        max_source_bytes: Maximum byte size of the uploaded source file.
        max_converted_pdf_bytes: Maximum byte size of a PDF produced by
            LibreOffice.  Checked with ``stat`` before reading it into memory.
        max_page_count: Maximum number of pages in the canonical PDF preview.
        max_page_pixels: Maximum pixel count (width × height) per rendered page
            at the configured DPI.  Checked *before* allocating the pixmap.
        max_aggregate_rendered_bytes: Maximum total byte size of all PNG images
            combined.  Prevents OOM when rendering many large pages.  Enforced
            incrementally after each page render.
    """

    max_source_bytes: int = 50 * 1024 * 1024  # 50 MB
    max_converted_pdf_bytes: int = 50 * 1024 * 1024  # 50 MB
    max_page_count: int = 500
    max_page_pixels: int = 3000 * 4000  # ~12 MP per page
    max_aggregate_rendered_bytes: int = 200 * 1024 * 1024  # 200 MB


_DEFAULT_LIMITS = PreviewLimits()


# ---------------------------------------------------------------------------
# Main class
# ---------------------------------------------------------------------------


class PdfPreviewGenerator:
    """Produce a canonical PDF preview and page images from a SourceDocument.

    For PDF sources the original bytes become the canonical preview unchanged.
    For DOCX sources the file is converted to PDF via LibreOffice headless;
    that converted PDF becomes the canonical preview.

    Page images are rendered from the canonical preview PDF so every bounding
    box produced by downstream stages references the same coordinate space.

    All PyMuPDF operations are serialised through ``_PYMUPDF_EXECUTOR``
    (max_workers=1).  Do not call pymupdf helpers from any other thread.

    Args:
        libreoffice_binary: Path or name of the LibreOffice executable.
            Defaults to ``"libreoffice"`` (expected on ``$PATH`` in the
            worker container).
        conversion_timeout_seconds: Maximum wall-clock seconds for one DOCX →
            PDF conversion.  Exceeded limit → ``RetryableJobError``.
        limits: Hard resource limits applied to source size, page count, page
            pixel area, and total rendered bytes.

    Raises:
        PermanentJobError: Input is corrupt, invalid, password-protected,
            exceeds a hard resource limit, or the source type is unsupported.
        RetryableJobError: LibreOffice timed out, binary not found, produced
            no output, or a transient infrastructure failure occurred.
    """

    def __init__(
        self,
        libreoffice_binary: str = _DEFAULT_LIBREOFFICE_BINARY,
        conversion_timeout_seconds: int = _DEFAULT_CONVERSION_TIMEOUT_SECONDS,
        limits: PreviewLimits = _DEFAULT_LIMITS,
    ) -> None:
        self._libreoffice_binary = libreoffice_binary
        self._conversion_timeout = conversion_timeout_seconds
        self._limits = limits

    async def generate(self, source: SourceDocument) -> PreviewDocument:
        """Generate the canonical PDF preview and page images.

        Runs all synchronous PDF/subprocess work off the event loop.
        PDF validation and rendering go through ``_PYMUPDF_EXECUTOR`` (max 1
        thread) to serialise pymupdf access.  LibreOffice subprocess runs on
        ``asyncio.to_thread`` (default pool) because it does not touch pymupdf
        state.

        Args:
            source: In-memory source document produced by ``ExamSourceLoader``.

        Returns:
            ``PreviewDocument`` whose ``pdf_content`` is the canonical preview
            and ``page_images`` are PNG bytes in 1-based page order.

        Raises:
            PermanentJobError: File is corrupt, password-protected, exceeds
                resource limits, has no pages, or the source type is
                unsupported.
            RetryableJobError: LibreOffice binary not found, timed out,
                produced no output / empty output, or a transient
                infrastructure error occurred.
        """
        t_start = time.monotonic()
        logger.info(
            "preview_generator: starting stage=generating_preview source_type=%s"
            " file_name_len=%d source_bytes=%d",
            source.source_type,
            len(source.file_name),
            len(source.content),
        )

        _check_source_size(source, self._limits)

        loop = asyncio.get_running_loop()

        if source.source_type is SourceDocumentType.PDF:
            # All pymupdf work runs on the dedicated single-thread executor.
            preview = await loop.run_in_executor(
                _PYMUPDF_EXECUTOR, self._generate_from_pdf, source
            )
        elif source.source_type is SourceDocumentType.DOCX:
            # LibreOffice subprocess runs on the default pool (no pymupdf state
            # touched there directly).  _generate_from_docx_sync submits pymupdf
            # work to _PYMUPDF_EXECUTOR via concurrent.futures.Future.result(),
            # which is safe to call from a non-asyncio thread.
            preview = await asyncio.to_thread(self._generate_from_docx_sync, source)
        else:
            raise PermanentJobError(
                f"Unsupported source type for preview generation: {source.source_type!r}"
            )

        duration_ms = int((time.monotonic() - t_start) * 1000)
        logger.info(
            "preview_generator: done source_type=%s page_count=%d"
            " rendered_bytes=%d duration_ms=%d",
            source.source_type,
            preview.page_count,
            sum(len(img) for img in preview.page_images),
            duration_ms,
        )
        return preview

    # ------------------------------------------------------------------
    # Private synchronous helpers (run inside executor / to_thread)
    # ------------------------------------------------------------------

    def _generate_from_pdf(self, source: SourceDocument) -> PreviewDocument:
        """Use the PDF bytes directly as canonical preview; render page images.

        Runs on ``_PYMUPDF_EXECUTOR`` — all pymupdf calls serialised.

        Args:
            source: SourceDocument whose ``content`` is raw PDF bytes.

        Returns:
            PreviewDocument with the original bytes as the canonical preview.

        Raises:
            PermanentJobError: PDF cannot be opened, is not a real PDF,
                was auto-repaired, is encrypted, has no pages, or exceeds
                resource limits.
        """
        pdf_bytes = source.content
        page_count, page_images = _validate_and_render_pdf(pdf_bytes, self._limits)

        return PreviewDocument(
            pdf_content=pdf_bytes,
            page_count=page_count,
            page_images=page_images,
        )

    def _generate_from_docx_sync(
        self,
        source: SourceDocument,
    ) -> PreviewDocument:
        """Convert DOCX → PDF (LibreOffice) then render (pymupdf) from a sync thread.

        Runs on the default thread pool executor.  LibreOffice subprocess does not
        touch pymupdf state.  PyMuPDF work is submitted to ``_PYMUPDF_EXECUTOR``
        via ``concurrent.futures.Future.result()`` — the correct way to call a
        ThreadPoolExecutor from a non-asyncio thread without a nested event loop.

        Args:
            source: SourceDocument whose ``content`` is DOCX bytes.

        Returns:
            PreviewDocument whose canonical preview is the converted PDF.

        Raises:
            PermanentJobError: LibreOffice output is invalid (non-PDF, repaired,
                encrypted, zero pages) or exceeds resource limits.
            RetryableJobError: LibreOffice binary not found, timed out,
                produced no output, produced an empty file, or a transient
                infrastructure error occurred.
        """
        _validate_docx_container(source.content)

        with _temporary_workspace() as work_dir:
            return self._convert_and_render(source, work_dir)

    async def convert_docx_to_pdf_bytes(self, content: bytes) -> bytes:
        """Convert DOCX bytes to PDF without rendering page images.

        Used by the document-preview worker so students can view Word
        attachments in PDF.js. LibreOffice still runs off the event loop.
        """
        _validate_docx_container(content)
        return await asyncio.to_thread(self._convert_docx_bytes_sync, content)

    def _convert_docx_bytes_sync(self, content: bytes) -> bytes:
        with _temporary_workspace() as work_dir:
            return self._convert_docx_to_pdf(content, work_dir)

    def _convert_and_render(
        self,
        source: SourceDocument,
        work_dir: Path,
    ) -> PreviewDocument:
        """Write DOCX bytes, call LibreOffice with an isolated profile, and render."""
        pdf_bytes = self._convert_docx_to_pdf(source.content, work_dir)

        # One executor submission owns the complete pymupdf Document lifetime:
        # open, validate, render, and close all happen on the same thread.
        page_count, page_images = _PYMUPDF_EXECUTOR.submit(
            _validate_and_render_pdf, pdf_bytes, self._limits
        ).result()

        return PreviewDocument(
            pdf_content=pdf_bytes,
            page_count=page_count,
            page_images=page_images,
        )

    def _convert_docx_to_pdf(self, content: bytes, work_dir: Path) -> bytes:
        """Write DOCX bytes and return LibreOffice PDF output.

        Raises:
            PermanentJobError: Output PDF exceeds resource limits.
            RetryableJobError: Binary not found, timeout, no output, empty
                output, or transient OS failure.
        """
        docx_path = work_dir / "source.docx"
        docx_path.write_bytes(content)

        # Isolated per-job LibreOffice user profile inside work_dir.
        # Prevents concurrent jobs from corrupting each other's LO state.
        lo_profile_dir = work_dir / "lo_profile"
        lo_profile_dir.mkdir(parents=True, exist_ok=True)
        lo_profile_uri = _path_to_file_uri(lo_profile_dir)

        logger.info(
            "preview_generator: invoking libreoffice binary=%s timeout=%ds",
            self._libreoffice_binary,
            self._conversion_timeout,
        )

        try:
            subprocess.run(
                [
                    self._libreoffice_binary,
                    f"-env:UserInstallation={lo_profile_uri}",
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(work_dir),
                    str(docx_path),
                ],
                timeout=self._conversion_timeout,
                check=True,
                shell=False,
                capture_output=True,
            )
        except FileNotFoundError as exc:
            # Binary not on PATH — infrastructure problem, retryable.
            logger.error(
                "preview_generator: libreoffice binary not found binary=%s",
                self._libreoffice_binary,
            )
            raise RetryableJobError(
                f"LibreOffice binary not found: {self._libreoffice_binary!r}. "
                "Ensure the worker container has libreoffice installed."
            ) from exc
        except subprocess.TimeoutExpired as exc:
            logger.warning(
                "preview_generator: libreoffice conversion timed out after %ds",
                self._conversion_timeout,
            )
            raise RetryableJobError(
                f"LibreOffice conversion timed out after {self._conversion_timeout}s"
            ) from exc
        except subprocess.CalledProcessError as exc:
            # Non-zero exit does NOT prove the DOCX is malformed — LibreOffice
            # can exit non-zero due to OOM, resource pressure, profile issues,
            # or container infrastructure problems.  Without reliable stderr
            # parsing (locale-dependent), we classify as retryable so a healthy
            # worker gets a chance to succeed.
            logger.error(
                "preview_generator: libreoffice exited with code=%d",
                exc.returncode,
            )
            raise RetryableJobError(
                f"LibreOffice conversion exited with code {exc.returncode}. "
                "May be a transient infrastructure failure; will be retried."
            ) from exc
        except OSError as exc:
            # Covers disk-full, permission errors, and other transient OS
            # failures that are worth retrying on a healthy worker.
            logger.error(
                "preview_generator: OS error during libreoffice invocation: %s",
                type(exc).__name__,
            )
            raise RetryableJobError(
                f"Transient OS error during LibreOffice conversion: {type(exc).__name__}"
            ) from exc

        # Missing or empty output: LibreOffice ran (exit 0) but produced
        # nothing.  This is most likely a runtime/profile failure, not a
        # malformed document — classify as retryable.
        converted_pdf_path = work_dir / "source.pdf"
        try:
            converted_pdf_size = converted_pdf_path.stat().st_size
        except FileNotFoundError as exc:
            raise RetryableJobError(
                "LibreOffice conversion completed (exit 0) but no output PDF "
                "was produced.  This is likely a runtime or profile failure."
            ) from exc

        if converted_pdf_size == 0:
            raise RetryableJobError(
                "LibreOffice produced an empty PDF file. "
                "This is likely a runtime or profile failure."
            )

        if converted_pdf_size > self._limits.max_converted_pdf_bytes:
            raise PermanentJobError(
                f"Converted PDF size {converted_pdf_size:,} bytes exceeds the "
                f"hard limit of {self._limits.max_converted_pdf_bytes:,} bytes."
            )

        pdf_bytes = converted_pdf_path.read_bytes()
        if not pdf_bytes:
            raise RetryableJobError(
                "LibreOffice output PDF became empty while being read. "
                "This is likely a transient filesystem failure."
            )

        if len(pdf_bytes) > self._limits.max_converted_pdf_bytes:
            raise PermanentJobError(
                f"Converted PDF size {len(pdf_bytes):,} bytes exceeds the "
                f"hard limit of {self._limits.max_converted_pdf_bytes:,} bytes."
            )

        return pdf_bytes


# ---------------------------------------------------------------------------
# Module-level helpers — pure / near-pure functions
# ---------------------------------------------------------------------------


def _validate_and_render_pdf(
    pdf_bytes: bytes,
    limits: PreviewLimits,
) -> tuple[int, tuple[bytes, ...]]:
    """Open, validate, render, and close a PDF on one executor thread.

    This callable owns the complete lifetime of every ``Document``, ``Page``,
    and ``Pixmap`` it creates.  It must be submitted as one unit to
    ``_PYMUPDF_EXECUTOR``; no mutable pymupdf object crosses a thread boundary.

    Validates:
    * Bytes parse as a real PDF (``is_pdf``).
    * PyMuPDF did not auto-repair the document (``is_repaired``): a repaired
      document cannot be the canonical preview because its byte stream is
      inconsistent with the parsed model, breaking bbox alignment.
    * Document is not password-protected.
    * Document has at least one page.
    * Page count does not exceed the configured limit.

    Args:
        pdf_bytes: Raw PDF content.
        limits: Resource limits to enforce.

    Returns:
        Page count and immutable PNG bytes in ascending page order.

    Raises:
        PermanentJobError: Any PDF or resource invariant is violated.
    """
    try:
        doc = pymupdf.open(stream=io.BytesIO(pdf_bytes), filetype="pdf")
    except Exception as exc:
        raise PermanentJobError(f"Cannot parse PDF: {type(exc).__name__}") from exc

    try:
        _validate_pdf_document(doc, limits)
        page_images = tuple(_render_all_pages(doc, limits))
        return len(page_images), page_images
    finally:
        doc.close()


def _validate_pdf_document(
    doc: pymupdf.Document,
    limits: PreviewLimits,
) -> None:
    """Enforce structural invariants on an open PDF document.

    The caller owns and closes ``doc`` on the same executor thread.

    Args:
        doc: Open document created by ``_validate_and_render_pdf``.
        limits: Resource limits to enforce.

    Raises:
        PermanentJobError: The document is not a canonical, processable PDF.
    """
    if not doc.is_pdf:
        raise PermanentJobError(
            "Uploaded file is not a valid PDF (is_pdf=False). "
            "Files masquerading as PDF (e.g. PNG/SVG with .pdf extension) are rejected."
        )

    if doc.is_repaired:
        raise PermanentJobError(
            "PDF required structural repair by PyMuPDF (is_repaired=True). "
            "A repaired document cannot serve as canonical preview because its "
            "byte stream does not match the parsed page model. "
            "Re-export the document from the authoring tool and resubmit."
        )

    if doc.is_encrypted:
        raise PermanentJobError(
            "PDF is password-protected and cannot be processed as canonical preview."
        )

    if doc.page_count == 0:
        raise PermanentJobError(
            "PDF has no pages and cannot be used as canonical preview."
        )

    page_count = doc.page_count
    if page_count > limits.max_page_count:
        raise PermanentJobError(
            f"PDF has {page_count} pages which exceeds the "
            f"hard limit of {limits.max_page_count} pages."
        )


def _render_all_pages(
    doc: pymupdf.Document,
    limits: PreviewLimits,
) -> list[bytes]:
    """Render every page of a PDF document to PNG bytes.

    Must be called on ``_PYMUPDF_EXECUTOR`` (serialised, single-thread).

    Pages are rendered in strict ascending-index order (page 1 first).
    ``max_page_pixels`` is checked *before* allocating the pixmap to avoid
    large memory allocations for oversized pages.  ``max_aggregate_rendered_bytes``
    is enforced incrementally after each page so rendering stops early.

    Args:
        doc: Open, validated ``pymupdf.Document`` (must pass
            ``_validate_pdf_document`` invariants).
        limits: Resource limits.

    Returns:
        List of PNG bytes, one entry per page, index 0 = page 1.

    Raises:
        PermanentJobError: A page exceeds ``max_page_pixels`` or total rendered
            output exceeds ``max_aggregate_rendered_bytes``.
    """
    images: list[bytes] = []
    aggregate_bytes = 0
    for page_index in range(doc.page_count):
        page = doc.load_page(page_index)
        rect = page.rect
        # Pre-render pixel area check — avoids allocating huge pixmap first.
        pixel_count = int(rect.width * _RENDER_DPI / 72) * int(
            rect.height * _RENDER_DPI / 72
        )
        if pixel_count > limits.max_page_pixels:
            raise PermanentJobError(
                f"Page {page_index + 1} has approximately {pixel_count:,} pixels "
                f"at {_RENDER_DPI} DPI, exceeding the hard limit of "
                f"{limits.max_page_pixels:,} pixels per page."
            )

        pixmap = page.get_pixmap(matrix=_RENDER_MATRIX, alpha=False)
        png_bytes = pixmap.tobytes("png")

        # Incremental aggregate check — stops rendering early on overflow.
        aggregate_bytes += len(png_bytes)
        if aggregate_bytes > limits.max_aggregate_rendered_bytes:
            raise PermanentJobError(
                f"Rendered page images exceed the aggregate limit of "
                f"{limits.max_aggregate_rendered_bytes // (1024 * 1024)} MB. "
                "Document is too large for preview generation."
            )

        images.append(png_bytes)

    return images


def _validate_docx_container(docx_bytes: bytes) -> None:
    """Validate that bytes form a readable, unencrypted DOCX OOXML container.

    Validation is deliberately structural only.  It verifies ZIP integrity and
    the minimum DOCX entries without parsing paragraphs, tables, images, or
    formulas owned by downstream extraction stages.

    Args:
        docx_bytes: Raw bytes declared as a DOCX source.

    Raises:
        PermanentJobError: The archive is corrupt, encrypted, unsupported, or
            missing required OOXML entries.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(docx_bytes), mode="r") as archive:
            entries = archive.infolist()

            if any(entry.flag_bits & 0x1 for entry in entries):
                raise PermanentJobError(
                    "DOCX is encrypted or password-protected and cannot be processed."
                )

            entry_names = {entry.filename for entry in entries}
            missing_entries = _REQUIRED_DOCX_ENTRIES - entry_names
            if missing_entries:
                missing = ", ".join(sorted(missing_entries))
                raise PermanentJobError(
                    f"DOCX is missing required OOXML entries: {missing}."
                )

            if archive.testzip() is not None:
                raise PermanentJobError(
                    "DOCX ZIP archive failed CRC validation and is corrupt."
                )
    except PermanentJobError:
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, ValueError) as exc:
        raise PermanentJobError(
            "DOCX is not a valid OOXML ZIP archive; it may be corrupt or "
            "password-protected."
        ) from exc
    except (RuntimeError, NotImplementedError) as exc:
        raise PermanentJobError(
            "DOCX uses encryption or an unsupported ZIP feature and cannot be processed."
        ) from exc


@contextmanager
def _temporary_workspace() -> Iterator[Path]:
    """Yield an isolated workspace and map local filesystem failures.

    Domain and unexpected programming errors are re-raised unchanged.  If
    cleanup fails while another exception is active, the original exception is
    preserved and the cleanup failure is logged without exposing the path.

    Yields:
        Path to an isolated temporary conversion workspace.

    Raises:
        RetryableJobError: Workspace creation or cleanup fails.
    """
    try:
        temp_dir = tempfile.TemporaryDirectory(prefix="exam_preview_")
    except OSError as exc:
        raise RetryableJobError(
            f"Could not create preview workspace: {type(exc).__name__}"
        ) from exc

    try:
        yield Path(temp_dir.name)
    except (PermanentJobError, RetryableJobError):
        _cleanup_temporary_directory(temp_dir, suppress_errors=True)
        raise
    except OSError as exc:
        _cleanup_temporary_directory(temp_dir, suppress_errors=True)
        raise RetryableJobError(
            f"Local filesystem failure during preview generation: {type(exc).__name__}"
        ) from exc
    except BaseException:
        _cleanup_temporary_directory(temp_dir, suppress_errors=True)
        raise
    else:
        _cleanup_temporary_directory(temp_dir, suppress_errors=False)


def _cleanup_temporary_directory(
    temp_dir: tempfile.TemporaryDirectory[str],
    *,
    suppress_errors: bool,
) -> None:
    """Clean a temporary directory while preserving any primary exception."""
    try:
        temp_dir.cleanup()
    except OSError as exc:
        if suppress_errors:
            logger.warning(
                "preview_generator: workspace cleanup failed error_type=%s",
                type(exc).__name__,
            )
            return
        raise RetryableJobError(
            f"Could not clean preview workspace: {type(exc).__name__}"
        ) from exc


def _check_source_size(source: SourceDocument, limits: PreviewLimits) -> None:
    """Reject oversized source files before any heavy processing.

    Args:
        source: The source document to check.
        limits: Hard resource limits.

    Raises:
        PermanentJobError: ``source.content`` exceeds ``max_source_bytes``.
    """
    if len(source.content) > limits.max_source_bytes:
        raise PermanentJobError(
            f"Source file size {len(source.content):,} bytes exceeds the "
            f"hard limit of {limits.max_source_bytes // (1024 * 1024)} MB."
        )


def _path_to_file_uri(path: Path) -> str:
    """Convert an absolute ``Path`` to a ``file://`` URI for LibreOffice.

    Args:
        path: Absolute filesystem path.

    Returns:
        A ``file://`` URI string suitable for ``-env:UserInstallation=``.
    """
    # Use forward slashes; Path.as_posix() handles Windows separators.
    return path.resolve().as_uri()
