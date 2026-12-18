"""Thin Mathpix Process Documents client that never returns vendor SDK types."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import zipfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePath
from typing import Any

import httpx

from app.core import ai_log, usage_meter
from app.core.config import Settings
from app.core.exceptions import PermanentJobError, RetryableJobError

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})
_PERMANENT_STATUS_CODES = frozenset({400, 401, 403, 404, 409, 413, 415, 422})
_IMAGE_EXTENSIONS = frozenset(
    {".png", ".jpg", ".jpeg", ".gif", ".webp", ".tif", ".tiff"}
)
_COMPLETED_STATUS = "completed"
_ERROR_STATUSES = frozenset({"error", "failed"})
_PERMANENT_ERROR_MARKERS = (
    "password",
    "encrypted",
    "unsupported",
    "invalid",
    "corrupt",
    "malformed",
    "not a pdf",
    "unable to open",
)


@dataclass(frozen=True, slots=True)
class MathpixFigure:
    """One image extracted from Mathpix ``mmd.zip``."""

    filename: str
    content: bytes
    content_type: str


@dataclass(frozen=True, slots=True)
class MathpixLine:
    """One mapped line from ``lines.json``."""

    line_id: str
    page_number: int
    line_type: str
    subtype: str | None
    text: str | None
    text_display: str | None
    polygon: tuple[float, ...]
    confidence: float | None
    conversion_output: bool
    parent_id: str | None = None
    column: int | None = None


@dataclass(frozen=True, slots=True)
class MathpixPage:
    """Page size used to normalize Mathpix regions to 0..1."""

    page_number: int
    width: float
    height: float
    lines: tuple[MathpixLine, ...]


@dataclass(frozen=True, slots=True)
class MathpixDocumentResult:
    """Provider-neutral Mathpix process-document output."""

    pdf_id: str
    mmd: str
    lines_json: bytes
    mmd_zip: bytes
    pages: tuple[MathpixPage, ...]
    figures: tuple[MathpixFigure, ...]


@dataclass(frozen=True, slots=True)
class MathpixDocumentContentResult:
    """Mathpix document output for content processing (no ``lines.json``)."""

    pdf_id: str
    mmd: str
    mmd_zip: bytes
    figures: tuple[MathpixFigure, ...]


@dataclass(frozen=True, slots=True)
class MathpixImageLine:
    """One ``line_data`` entry from Mathpix ``/v3/text``."""

    line_type: str
    text: str | None
    latex: str | None
    confidence: float | None
    polygon: tuple[tuple[float, float], ...]


@dataclass(frozen=True, slots=True)
class MathpixImageResult:
    """Provider-neutral Mathpix ``/v3/text`` output."""

    text: str
    latex: str | None
    confidence: float | None
    line_data: tuple[MathpixImageLine, ...]


class MathpixClient:
    """Call Mathpix ``/v3/pdf`` and ``/v3/text`` and map failures to job errors.

    Raw httpx responses never leave this module. Timeout, rate limits, and
    network failures become ``RetryableJobError``. Missing credentials or
    unsupported documents become ``PermanentJobError``.

    Args:
        settings: Application settings containing Mathpix credentials.
        http_client: Optional injected async HTTP client (tests only).
    """

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.AsyncClient | Any | None = None,
    ) -> None:
        self._app_id = settings.mathpix_app_id
        self._app_key = settings.mathpix_app_key
        self._base_url = (settings.mathpix_api_url or "https://api.mathpix.com").rstrip(
            "/"
        )
        self._timeout_seconds = settings.mathpix_timeout_seconds
        self._poll_interval_seconds = settings.mathpix_poll_interval_seconds
        self._image_cost_usd = settings.mathpix_image_cost_usd
        self._pdf_page_cost_usd = settings.mathpix_pdf_page_cost_usd
        self._http_client = http_client

    async def process_document(
        self,
        content: bytes,
        file_name: str,
    ) -> MathpixDocumentResult:
        """Submit a document, wait until completed, and download artifacts.

        Args:
            content: Original uploaded file bytes (PDF or office formats).
            file_name: Original file name used as the multipart filename.

        Returns:
            Mapped Mathpix pages, lines, MMD, zip, and figures.

        Raises:
            PermanentJobError: Empty input, missing credentials, or rejected file.
            RetryableJobError: Timeout, rate limit, or transient Mathpix error.
        """
        with ai_log.capture(
            provider="mathpix",
            operation="process_document",
            model="mathpix",
            request={"fileName": file_name, "bytes": len(content)},
        ) as call:
            result = await self._process_document(content, file_name)
            if call:
                call.set_output({"pdfId": result.pdf_id, "mmd": result.mmd})
            return result

    async def _process_document(
        self, content: bytes, file_name: str
    ) -> MathpixDocumentResult:
        if not content:
            raise PermanentJobError("Mathpix input is empty.")

        pdf_id = await self.submit_pdf(content, file_name)
        reported_pages = await self.wait_until_completed(pdf_id)
        mmd = await self.download_mmd(pdf_id)
        lines_json = await self.download_lines(pdf_id)
        mmd_zip = await self.download_mmd_zip(pdf_id)
        pages = parse_lines_json(lines_json)
        self._bill_pages(max(reported_pages, len(pages)))
        figures = extract_figures_from_zip(mmd_zip)
        logger.info(
            "Mathpix mapped pdf_id=%s pages=%s lines=%s figures=%s",
            pdf_id,
            len(pages),
            sum(len(page.lines) for page in pages),
            len(figures),
        )
        return MathpixDocumentResult(
            pdf_id=pdf_id,
            mmd=mmd,
            lines_json=lines_json,
            mmd_zip=mmd_zip,
            pages=pages,
            figures=figures,
        )

    async def process_document_content(
        self,
        content: bytes,
        file_name: str,
    ) -> MathpixDocumentContentResult:
        """Submit a document and download MMD plus extracted figures only.

        Unlike ``process_document``, this path does not download ``lines.json``.
        Use it for student-answer / teacher-reference files, not exam import.

        Args:
            content: Original PDF or office-document bytes.
            file_name: Original file name used as the multipart filename.

        Returns:
            MMD text, zip bytes, and figures from ``mmd.zip``.

        Raises:
            PermanentJobError: Empty input, missing credentials, or rejected file.
            RetryableJobError: Timeout, rate limit, or transient Mathpix error.
        """
        with ai_log.capture(
            provider="mathpix",
            operation="process_document_content",
            model="mathpix",
            request={"fileName": file_name, "bytes": len(content)},
        ) as call:
            result = await self._process_document_content(content, file_name)
            if call:
                call.set_output({"pdfId": result.pdf_id, "mmd": result.mmd})
            return result

    async def _process_document_content(
        self, content: bytes, file_name: str
    ) -> MathpixDocumentContentResult:
        if not content:
            raise PermanentJobError("Mathpix input is empty.")

        pdf_id = await self.submit_pdf(content, file_name)
        reported_pages = await self.wait_until_completed(pdf_id)
        mmd = await self.download_mmd(pdf_id)
        mmd_zip = await self.download_mmd_zip(pdf_id)
        self._bill_pages(max(reported_pages, 1))
        figures = extract_figures_from_zip(mmd_zip)
        logger.info(
            "Mathpix document content mapped pdf_id=%s figures=%s mmd_chars=%s",
            pdf_id,
            len(figures),
            len(mmd),
        )
        return MathpixDocumentContentResult(
            pdf_id=pdf_id,
            mmd=mmd,
            mmd_zip=mmd_zip,
            figures=figures,
        )

    async def process_image(
        self,
        content: bytes,
        content_type: str | None = None,
    ) -> MathpixImageResult:
        """OCR an image via Mathpix ``/v3/text`` with ``include_line_data``.

        Args:
            content: Original image bytes. Must not be empty.
            content_type: MIME type used in the data URI (default image/jpeg).

        Returns:
            OCR text, optional LaTeX, overall confidence, and mapped line_data.

        Raises:
            PermanentJobError: Empty input, missing credentials, or rejected image.
            RetryableJobError: Timeout, rate limit, or transient Mathpix error.
        """
        with ai_log.capture(
            provider="mathpix",
            operation="process_image",
            model="mathpix",
            request={"bytes": len(content), "contentType": content_type},
        ) as call:
            result = await self._process_image(content, content_type)
            if call:
                call.set_output({"text": result.text, "confidence": result.confidence})
            return result

    async def _process_image(
        self, content: bytes, content_type: str | None
    ) -> MathpixImageResult:
        if not content:
            raise PermanentJobError("Mathpix input is empty.")

        mime = _image_mime(content_type, content)
        payload = {
            "src": f"data:{mime};base64,{base64.b64encode(content).decode('ascii')}",
            "formats": ["text", "latex_styled"],
            "include_line_data": True,
        }
        response = await self._request_json("POST", "/v3/text", json_body=payload)
        # Mathpix bills the request even when the image holds no readable text.
        usage_meter.record_vendor_cost(self._image_cost_usd)
        result = _map_image_result(response)
        logger.info(
            "Mathpix image OCR text_chars=%s latex=%s confidence=%s line_data=%s",
            len(result.text),
            result.latex is not None,
            result.confidence,
            len(result.line_data),
        )
        return result

    def _bill_pages(self, pages: int) -> None:
        """Add the per-page Mathpix charge to the active usage meter."""
        usage_meter.record_vendor_cost(self._pdf_page_cost_usd * max(0, pages))

    async def submit_pdf(self, content: bytes, file_name: str) -> str:
        """POST ``/v3/pdf`` and return ``pdf_id``."""
        safe_name = _safe_filename(file_name)
        options = json.dumps({"conversion_formats": {"mmd.zip": True}})
        files = {
            "file": (safe_name, content, _content_type_for_filename(safe_name)),
            "options_json": (None, options, "application/json"),
        }
        payload = await self._request_json("POST", "/v3/pdf", files=files)
        pdf_id = payload.get("pdf_id")
        if not isinstance(pdf_id, str) or not pdf_id.strip():
            raise PermanentJobError("Mathpix did not return a pdf_id.")
        logger.info("Mathpix submitted pdf_id=%s", pdf_id)
        return pdf_id.strip()

    async def wait_until_completed(self, pdf_id: str) -> int:
        """Poll until ``completed`` or the overall timeout elapses; return the page count (0 if unknown)."""
        deadline = asyncio.get_event_loop().time() + self._timeout_seconds
        while True:
            remaining = deadline - asyncio.get_event_loop().time()
            if remaining <= 0:
                raise RetryableJobError("Mathpix document processing timed out.")
            payload = await self._request_json("GET", f"/v3/pdf/{pdf_id}")
            status = str(payload.get("status") or "").strip().lower()
            if status == _COMPLETED_STATUS:
                return _page_count(payload)
            if status in _ERROR_STATUSES:
                raise _map_processing_error(payload)
            await asyncio.sleep(min(self._poll_interval_seconds, max(remaining, 0.1)))

    async def download_mmd(self, pdf_id: str) -> str:
        """Download ``.mmd`` as text."""
        content = await self._request_bytes("GET", f"/v3/pdf/{pdf_id}.mmd")
        return content.decode("utf-8")

    async def download_lines(self, pdf_id: str) -> bytes:
        """Download ``.lines.json`` bytes."""
        return await self._request_bytes("GET", f"/v3/pdf/{pdf_id}.lines.json")

    async def download_mmd_zip(self, pdf_id: str) -> bytes:
        """Download ``.mmd.zip`` bytes."""
        return await self._request_bytes("GET", f"/v3/pdf/{pdf_id}.mmd.zip")

    def _auth_headers(self) -> dict[str, str]:
        app_id, app_key = self._require_credentials()
        return {"app_id": app_id, "app_key": app_key}

    def _require_credentials(self) -> tuple[str, str]:
        if not self._app_id or not self._app_key:
            raise PermanentJobError("Mathpix is not configured.")
        return self._app_id, self._app_key

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        files: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        content = await self._request_bytes(
            method, path, files=files, json_body=json_body
        )
        if not content:
            return {}
        try:
            payload = json.loads(content.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise PermanentJobError("Mathpix returned invalid JSON.") from error
        if not isinstance(payload, dict):
            raise PermanentJobError("Mathpix returned an unexpected JSON payload.")
        return payload

    async def _request_bytes(
        self,
        method: str,
        path: str,
        *,
        files: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> bytes:
        url = f"{self._base_url}{path}"
        try:
            response = await self._send(method, url, files=files, json_body=json_body)
        except httpx.TimeoutException as error:
            raise RetryableJobError("Mathpix request timed out.") from error
        except httpx.HTTPError as error:
            raise RetryableJobError("Mathpix request failed transiently.") from error
        return _read_success_body(response)

    async def _send(
        self,
        method: str,
        url: str,
        *,
        files: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> httpx.Response:
        headers = self._auth_headers()
        timeout = httpx.Timeout(self._timeout_seconds)
        request_kwargs: dict[str, Any] = {
            "headers": headers,
            "timeout": timeout,
        }
        if json_body is not None:
            request_kwargs["json"] = json_body
        elif files is not None:
            request_kwargs["files"] = files
        if self._http_client is not None:
            return await self._http_client.request(method, url, **request_kwargs)
        async with httpx.AsyncClient(timeout=timeout) as client:
            return await client.request(method, url, **request_kwargs)


def _page_count(payload: dict[str, Any]) -> int:
    """Page count Mathpix reports on a completed document (0 when absent)."""
    try:
        return max(0, int(payload.get("num_pages") or 0))
    except (TypeError, ValueError):
        return 0


def parse_lines_json(lines_json: bytes) -> tuple[MathpixPage, ...]:
    """Map Mathpix ``lines.json`` bytes into internal pages and lines."""
    try:
        payload = json.loads(lines_json.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PermanentJobError("Mathpix lines.json is not valid JSON.") from error
    if not isinstance(payload, dict):
        raise PermanentJobError("Mathpix lines.json must be a JSON object.")

    raw_pages = payload.get("pages")
    if not isinstance(raw_pages, list) or not raw_pages:
        raise PermanentJobError("Mathpix lines.json contained no pages.")

    pages: list[MathpixPage] = []
    for raw_page in raw_pages:
        if not isinstance(raw_page, dict):
            continue
        page_number = _optional_int(
            raw_page.get("page")
            if raw_page.get("page") is not None
            else raw_page.get("page_number")
        )
        width = _optional_float(raw_page.get("page_width"))
        height = _optional_float(raw_page.get("page_height"))
        if page_number is None or page_number < 1 or width is None or height is None:
            logger.warning("Skipping Mathpix page missing page_number or size")
            continue
        if width <= 0 or height <= 0:
            logger.warning(
                "Skipping Mathpix page with non-positive size page_number=%s",
                page_number,
            )
            continue
        lines: list[MathpixLine] = []
        for index, raw_line in enumerate(raw_page.get("lines") or ()):
            mapped = _map_line(raw_line, page_number, index)
            if mapped is not None:
                lines.append(mapped)
        pages.append(
            MathpixPage(
                page_number=page_number,
                width=width,
                height=height,
                lines=tuple(lines),
            )
        )
    if not pages:
        raise PermanentJobError("Mathpix lines.json contained no usable pages.")
    return tuple(pages)


def _map_image_result(payload: dict[str, Any]) -> MathpixImageResult:
    """Map a ``/v3/text`` JSON body to ``MathpixImageResult``."""
    error = payload.get("error")
    if isinstance(error, str) and error.strip():
        logger.warning(
            "Mathpix image error=%s error_info=%s",
            error,
            payload.get("error_info"),
        )
        raise PermanentJobError("Mathpix rejected the image.")

    text = _optional_text(payload.get("text")) or ""
    latex = _optional_text(
        payload.get("latex_styled")
        if payload.get("latex_styled") is not None
        else payload.get("latex")
    )
    confidence = _optional_confidence(
        payload.get("confidence")
        if payload.get("confidence") is not None
        else payload.get("confidence_rate")
    )
    raw_lines = payload.get("line_data")
    lines: list[MathpixImageLine] = []
    if isinstance(raw_lines, list):
        for raw_line in raw_lines:
            mapped = _map_image_line(raw_line)
            if mapped is not None:
                lines.append(mapped)
    return MathpixImageResult(
        text=text,
        latex=latex,
        confidence=confidence,
        line_data=tuple(lines),
    )


def _map_image_line(raw_line: Any) -> MathpixImageLine | None:
    if not isinstance(raw_line, dict):
        return None
    line_type = str(raw_line.get("type") or "text").strip() or "text"
    text = _optional_text(raw_line.get("text"))
    latex = _optional_text(
        raw_line.get("latex_styled")
        if raw_line.get("latex_styled") is not None
        else raw_line.get("latex")
    )
    polygon = _cnt_to_points(raw_line.get("cnt"))
    if not polygon:
        polygon = _region_to_points(raw_line.get("region"))
    return MathpixImageLine(
        line_type=line_type,
        text=text,
        latex=latex,
        confidence=_optional_confidence(
            raw_line.get("confidence")
            if raw_line.get("confidence") is not None
            else raw_line.get("confidence_rate")
        ),
        polygon=polygon,
    )


def _cnt_to_points(cnt: Any) -> tuple[tuple[float, float], ...]:
    if not isinstance(cnt, list) or not cnt:
        return ()
    points: list[tuple[float, float]] = []
    for item in cnt:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            try:
                points.append((float(item[0]), float(item[1])))
            except (TypeError, ValueError):
                return ()
        else:
            return ()
    return tuple(points)


def _region_to_points(region: Any) -> tuple[tuple[float, float], ...]:
    if not isinstance(region, dict):
        return ()
    try:
        x = float(
            region["top_left_x"] if "top_left_x" in region else region.get("x", 0)
        )
        y = float(
            region["top_left_y"] if "top_left_y" in region else region.get("y", 0)
        )
        width = float(region.get("width", 0))
        height = float(region.get("height", 0))
    except (TypeError, ValueError):
        return ()
    if width <= 0 or height <= 0:
        return ()
    return (
        (x, y),
        (x + width, y),
        (x + width, y + height),
        (x, y + height),
    )


def _image_mime(content_type: str | None, content: bytes) -> str:
    declared = (content_type or "").split(";", 1)[0].strip().lower()
    if declared in {
        "image/png",
        "image/jpeg",
        "image/jpg",
        "image/gif",
        "image/webp",
        "image/tiff",
    }:
        return "image/jpeg" if declared == "image/jpg" else declared
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"GIF87a") or content.startswith(b"GIF89a"):
        return "image/gif"
    if content.startswith(b"RIFF") and b"WEBP" in content[:16]:
        return "image/webp"
    return "image/jpeg"


def extract_figures_from_zip(mmd_zip: bytes) -> tuple[MathpixFigure, ...]:
    """Return image files from ``mmd.zip``; skip text artifacts."""
    if not mmd_zip:
        return ()
    try:
        archive = zipfile.ZipFile(BytesIO(mmd_zip))
    except zipfile.BadZipFile:
        logger.warning("Mathpix mmd.zip is not a valid zip archive")
        return ()

    figures: list[MathpixFigure] = []
    with archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = PurePath(info.filename).name
            suffix = PurePath(name).suffix.lower()
            if suffix not in _IMAGE_EXTENSIONS:
                continue
            try:
                content = archive.read(info)
            except (KeyError, RuntimeError, zipfile.BadZipFile):
                continue
            if not content:
                continue
            figures.append(
                MathpixFigure(
                    filename=name,
                    content=content,
                    content_type=_image_content_type(suffix),
                )
            )
    return tuple(figures)


def _map_line(raw_line: Any, page_number: int, index: int) -> MathpixLine | None:
    if not isinstance(raw_line, dict):
        return None
    line_type = str(raw_line.get("type") or "text").strip() or "text"
    subtype_raw = raw_line.get("subtype")
    subtype = str(subtype_raw).strip() if subtype_raw else None
    text = _optional_text(raw_line.get("text"))
    text_display = _optional_text(raw_line.get("text_display"))
    polygon = _polygon_from_line(raw_line)
    conversion_output = raw_line.get("conversion_output")
    parent_raw = raw_line.get("parent_id")
    if parent_raw in (None, ""):
        parent_raw = raw_line.get("parent")
    parent_id = str(parent_raw).strip() if parent_raw not in (None, "") else None
    return MathpixLine(
        line_id=str(raw_line.get("id") or f"p{page_number}-l{index}"),
        page_number=page_number,
        line_type=line_type,
        subtype=subtype,
        text=text,
        text_display=text_display,
        polygon=polygon,
        confidence=_optional_confidence(
            raw_line.get("confidence_rate")
            if raw_line.get("confidence_rate") is not None
            else raw_line.get("confidence")
        ),
        conversion_output=(
            True if conversion_output is None else bool(conversion_output)
        ),
        parent_id=parent_id,
        column=_optional_int(raw_line.get("column")),
    )


def _polygon_from_line(raw_line: dict[str, Any]) -> tuple[float, ...]:
    cnt = raw_line.get("cnt")
    if isinstance(cnt, list) and cnt:
        coords: list[float] = []
        for point in cnt:
            if isinstance(point, (list, tuple)) and len(point) >= 2:
                try:
                    coords.extend((float(point[0]), float(point[1])))
                except (TypeError, ValueError):
                    coords = []
                    break
            else:
                coords = []
                break
        if len(coords) >= 4:
            return tuple(coords)

    region = raw_line.get("region")
    if isinstance(region, dict):
        try:
            x = float(
                region["top_left_x"] if "top_left_x" in region else region.get("x", 0)
            )
            y = float(
                region["top_left_y"] if "top_left_y" in region else region.get("y", 0)
            )
            width = float(region.get("width", 0))
            height = float(region.get("height", 0))
        except (TypeError, ValueError):
            return ()
        if width > 0 and height > 0:
            return (x, y, x + width, y, x + width, y + height, x, y + height)
    return ()


def _read_success_body(response: httpx.Response) -> bytes:
    status_code = response.status_code
    if status_code in _RETRYABLE_STATUS_CODES:
        raise RetryableJobError("Mathpix returned a transient error.")
    if status_code in _PERMANENT_STATUS_CODES or (
        status_code is not None and 400 <= status_code < 500
    ):
        raise PermanentJobError("Mathpix rejected the document or credentials.")
    if status_code is not None and status_code >= 500:
        raise RetryableJobError("Mathpix returned a transient error.")
    if status_code != 200:
        raise RetryableJobError("Mathpix returned an unexpected HTTP error.")
    return response.content or b""


def _map_processing_error(
    payload: dict[str, Any],
) -> PermanentJobError | RetryableJobError:
    message = str(payload.get("error") or payload.get("error_info") or "").lower()
    if any(marker in message for marker in _PERMANENT_ERROR_MARKERS):
        return PermanentJobError("Mathpix rejected the document.")
    return RetryableJobError("Mathpix document processing failed transiently.")


def _safe_filename(file_name: str) -> str:
    name = PurePath(file_name.replace("\\", "/")).name.strip()
    return name or "document.pdf"


def _content_type_for_filename(file_name: str) -> str:
    suffix = PurePath(file_name).suffix.lower()
    return {
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ".doc": "application/msword",
        ".wpd": "application/vnd.wordperfect",
        ".odt": "application/vnd.oasis.opendocument.text",
    }.get(suffix, "application/octet-stream")


def _image_content_type(suffix: str) -> str:
    return {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif": "image/gif",
        ".webp": "image/webp",
        ".tif": "image/tiff",
        ".tiff": "image/tiff",
    }.get(suffix, "application/octet-stream")


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _optional_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _optional_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _optional_confidence(value: Any) -> float | None:
    if value is None:
        return None
    try:
        confidence = float(value)
    except (TypeError, ValueError):
        return None
    return min(max(confidence, 0.0), 1.0)
