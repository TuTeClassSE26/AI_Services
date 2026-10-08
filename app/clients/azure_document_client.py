"""Thin Azure Document Intelligence client that never returns SDK types.

Math parity: per-page ``prebuilt-layout`` with FORMULAS + MARKDOWN, using
``AnalyzeDocumentRequest(bytes_source=...)`` and the ``pages`` filter.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import pymupdf
from azure.ai.documentintelligence.aio import DocumentIntelligenceClient
from azure.ai.documentintelligence.models import (
    AnalyzeDocumentRequest,
    DocumentAnalysisFeature,
    DocumentContentFormat,
)
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import (
    HttpResponseError,
    ServiceRequestError,
    ServiceResponseError,
)

from app.core.config import Settings
from app.core.exceptions import PermanentJobError, RetryableJobError
from app.schemas.documents import ParsedDocument

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})
_PERMANENT_STATUS_CODES = frozenset({400, 401, 403, 404, 409, 413, 415, 422})
_TOO_LARGE_MARKERS = (
    "too large",
    "payload too large",
    "request entity too large",
    "max size",
    "maximum size",
    "content length",
    "file size",
    "limit exceeded",
)
_LAYOUT_MODEL_ID = "prebuilt-layout"
_DEFAULT_TIMEOUT_SECONDS = 60.0


@dataclass(frozen=True, slots=True)
class AzureLayoutPage:
    """Page size used to normalize Azure polygons to 0..1."""

    page_number: int
    width: float
    height: float


@dataclass(frozen=True, slots=True)
class AzureLayoutRegion:
    """One provider-neutral layout region extracted from Azure."""

    kind: str
    page_number: int
    text: str | None
    polygon: tuple[float, ...]
    confidence: float | None = None


@dataclass(frozen=True, slots=True)
class AzureLayoutResult:
    """Mapped Azure layout output safe to pass into exam import stages."""

    pages: tuple[AzureLayoutPage, ...]
    regions: tuple[AzureLayoutRegion, ...]


class AzureDocumentClient:
    """Call Azure Layout and map the SDK result to AzureLayoutResult.

    Matches Math: one Azure call per PDF page (``pages="N"``), MARKDOWN content
    format, and ``AnalyzeDocumentRequest(bytes_source=...)``. Azure
    ``AnalyzeResult`` must not escape this module.

    Args:
        settings: Application settings containing Azure endpoint and key.
        timeout_seconds: Maximum seconds for each per-page Azure call,
            including the initial request and polling.
        sdk_client: Optional injected async SDK client (tests only).
    """

    def __init__(
        self,
        settings: Settings,
        timeout_seconds: float | None = None,
        *,
        sdk_client: Any | None = None,
    ) -> None:
        self._endpoint = settings.azure_document_intelligence_endpoint
        self._api_key = settings.azure_document_intelligence_api_key
        if timeout_seconds is None:
            timeout_seconds = settings.azure_document_intelligence_timeout_seconds
        self._timeout_seconds = timeout_seconds
        self._sdk_client = sdk_client

    async def analyze(self, content: bytes) -> ParsedDocument:
        """Legacy document parse API; exam import uses ``analyze_layout``."""
        del content
        raise NotImplementedError(
            "Use AzureDocumentClient.analyze_layout for exam import"
        )

    async def analyze_layout(
        self,
        content: bytes,
        *,
        page_count: int | None = None,
    ) -> AzureLayoutResult:
        """Analyze a canonical PDF with prebuilt-layout (Math per-page style).

        Args:
            content: PDF bytes from the canonical preview.
            page_count: Known preview page count. When omitted, counted via
                PyMuPDF (same as Math ``count_pdf_pages``).

        Returns:
            Pages and regions without Azure SDK types. Page numbers are the
            real 1-based preview indices (Azure's single-page slice remapped).

        Raises:
            PermanentJobError: Empty content, missing credentials,
                unsupported/invalid document, or document too large.
            RetryableJobError: Timeout, rate limit, or transient Azure error.
        """
        if not content:
            raise PermanentJobError("Azure layout input is empty.")

        resolved_count = (
            page_count if page_count is not None else count_pdf_pages(content)
        )
        if resolved_count < 1:
            raise PermanentJobError("Azure layout PDF has no pages.")

        try:
            if self._sdk_client is not None:
                mapped = await self._analyze_per_page(
                    self._sdk_client,
                    content,
                    resolved_count,
                )
            else:
                endpoint, api_key = self._require_credentials()
                async with DocumentIntelligenceClient(
                    endpoint,
                    AzureKeyCredential(api_key),
                ) as sdk_client:
                    mapped = await self._analyze_per_page(
                        sdk_client,
                        content,
                        resolved_count,
                    )
        except TimeoutError as error:
            raise RetryableJobError("Azure layout analysis timed out.") from error
        except HttpResponseError as error:
            raise _map_http_error(error) from error
        except (ServiceRequestError, ServiceResponseError) as error:
            raise RetryableJobError(
                "Azure layout request failed transiently."
            ) from error

        logger.info(
            "Azure layout mapped pages=%s regions=%s per_page_calls=%s",
            len(mapped.pages),
            len(mapped.regions),
            resolved_count,
        )
        return mapped

    async def _analyze_per_page(
        self,
        sdk_client: Any,
        content: bytes,
        page_count: int,
    ) -> AzureLayoutResult:
        page_layouts: list[tuple[int, AzureLayoutResult]] = []
        for page_no in range(1, page_count + 1):
            raw_result = await self._poll_analyze(
                sdk_client,
                content,
                pages=str(page_no),
            )
            page_layouts.append(
                (page_no, layout_result_from_analyze_result(raw_result))
            )
            logger.info(
                "Azure layout page done page=%s/%s regions=%s",
                page_no,
                page_count,
                len(page_layouts[-1][1].regions),
            )
        return merge_page_layouts(page_layouts)

    async def _poll_analyze(
        self,
        sdk_client: Any,
        content: bytes,
        *,
        pages: str | None = None,
    ) -> Any:
        async def _analyze() -> Any:
            kwargs: dict[str, Any] = {
                "body": AnalyzeDocumentRequest(bytes_source=content),
                "output_content_format": DocumentContentFormat.MARKDOWN,
                "features": [DocumentAnalysisFeature.FORMULAS],
            }
            if pages:
                kwargs["pages"] = pages
            poller = await sdk_client.begin_analyze_document(
                _LAYOUT_MODEL_ID,
                **kwargs,
            )
            return await poller.result()

        return await asyncio.wait_for(_analyze(), timeout=self._timeout_seconds)

    def _require_credentials(self) -> tuple[str, str]:
        if not self._endpoint or not self._api_key:
            raise PermanentJobError("Azure Document Intelligence is not configured.")
        return self._endpoint, self._api_key


def count_pdf_pages(content: bytes) -> int:
    """Count PDF pages with PyMuPDF (Math ``count_pdf_pages`` equivalent)."""
    try:
        document = pymupdf.open(stream=content, filetype="pdf")
    except Exception as error:  # noqa: BLE001
        raise PermanentJobError("Azure layout PDF could not be opened.") from error
    try:
        return int(document.page_count)
    finally:
        document.close()


def remap_layout_to_page(layout: AzureLayoutResult, page_no: int) -> AzureLayoutResult:
    """Force all geometry onto ``page_no`` (Azure single-page slices often return 1)."""
    if layout.pages:
        first = layout.pages[0]
        pages: tuple[AzureLayoutPage, ...] = (
            AzureLayoutPage(
                page_number=page_no,
                width=first.width,
                height=first.height,
            ),
        )
    else:
        pages = ()
    regions = tuple(
        AzureLayoutRegion(
            kind=region.kind,
            page_number=page_no,
            text=region.text,
            polygon=region.polygon,
            confidence=region.confidence,
        )
        for region in layout.regions
    )
    return AzureLayoutResult(pages=pages, regions=regions)


def merge_page_layouts(
    page_layouts: Sequence[tuple[int, AzureLayoutResult]],
) -> AzureLayoutResult:
    """Merge per-page Azure results into one layout (Math ``_merge_layouts``)."""
    pages: list[AzureLayoutPage] = []
    regions: list[AzureLayoutRegion] = []
    for page_no, layout in page_layouts:
        remapped = remap_layout_to_page(layout, page_no)
        pages.extend(remapped.pages)
        regions.extend(remapped.regions)
    return AzureLayoutResult(pages=tuple(pages), regions=tuple(regions))


def layout_result_from_analyze_result(result: Any) -> AzureLayoutResult:
    """Map a duck-typed Azure AnalyzeResult into AzureLayoutResult.

    Args:
        result: Azure AnalyzeResult or a test double with the same attributes.

    Returns:
        Internal pages and regions. Malformed elements are skipped.
    """
    pages = _map_pages(getattr(result, "pages", None) or ())
    page_numbers = {page.page_number for page in pages}
    regions: list[AzureLayoutRegion] = []

    for paragraph in getattr(result, "paragraphs", None) or ():
        role = getattr(paragraph, "role", None)
        kind = "formula" if role == "formulaBlock" else "text"
        mapped = _region_from_element(
            kind=kind,
            element=paragraph,
            text=getattr(paragraph, "content", None),
            confidence=None,
            page_numbers=page_numbers,
        )
        if mapped is not None:
            regions.append(mapped)

    for table in getattr(result, "tables", None) or ():
        mapped = _region_from_element(
            kind="table",
            element=table,
            text=_table_text(table),
            confidence=None,
            page_numbers=page_numbers,
        )
        if mapped is not None:
            regions.append(mapped)

    for figure in getattr(result, "figures", None) or ():
        caption = getattr(figure, "caption", None)
        caption_text = (
            getattr(caption, "content", None) if caption is not None else None
        )
        mapped = _region_from_element(
            kind="image",
            element=figure,
            text=caption_text,
            confidence=None,
            page_numbers=page_numbers,
        )
        if mapped is not None:
            regions.append(mapped)

    for page in getattr(result, "pages", None) or ():
        page_number = getattr(page, "page_number", None)
        if page_number not in page_numbers:
            continue
        for formula in getattr(page, "formulas", None) or ():
            polygon = flatten_polygon(getattr(formula, "polygon", None))
            if len(polygon) < 4:
                logger.warning(
                    "Skipping Azure formula missing polygon page_number=%s",
                    page_number,
                )
                continue
            raw_text = getattr(formula, "value", None)
            text = str(raw_text).strip() if raw_text is not None else None
            if not text:
                text = None
            regions.append(
                AzureLayoutRegion(
                    kind="formula",
                    page_number=int(page_number),
                    text=text,
                    polygon=polygon,
                    confidence=_optional_confidence(
                        getattr(formula, "confidence", None)
                    ),
                )
            )

    return AzureLayoutResult(pages=tuple(pages), regions=tuple(regions))


def _map_pages(pages: Sequence[Any]) -> list[AzureLayoutPage]:
    mapped: list[AzureLayoutPage] = []
    for page in pages:
        page_number = getattr(page, "page_number", None)
        width = getattr(page, "width", None)
        height = getattr(page, "height", None)
        if page_number is None or width is None or height is None:
            logger.warning("Skipping Azure page missing page_number or size")
            continue
        if float(width) <= 0 or float(height) <= 0:
            logger.warning(
                "Skipping Azure page with non-positive size page_number=%s", page_number
            )
            continue
        mapped.append(
            AzureLayoutPage(
                page_number=int(page_number),
                width=float(width),
                height=float(height),
            )
        )
    return mapped


def _region_from_element(
    *,
    kind: str,
    element: Any,
    text: str | None,
    confidence: float | None,
    page_numbers: set[int],
) -> AzureLayoutRegion | None:
    regions = getattr(element, "bounding_regions", None) or ()
    if not regions:
        logger.warning("Skipping Azure %s region without bounding_regions", kind)
        return None
    first = regions[0]
    page_number = getattr(first, "page_number", None)
    polygon = flatten_polygon(getattr(first, "polygon", None))
    if page_number is None or page_number not in page_numbers or len(polygon) < 4:
        logger.warning(
            "Skipping Azure %s region with incomplete geometry page_number=%s",
            kind,
            page_number,
        )
        return None
    return AzureLayoutRegion(
        kind=kind,
        page_number=int(page_number),
        text=str(text) if text else None,
        polygon=polygon,
        confidence=_optional_confidence(confidence),
    )


def flatten_polygon(raw: Any) -> tuple[float, ...]:
    """Normalize Azure polygon payloads to a flat ``x, y, x, y, ...`` tuple.

    Accepts the SDK's usual ``list[float]`` and the alternate point forms
    ``[{x, y}, ...]``, objects with ``x``/``y``, or ``[[x, y], ...]``.
    """
    if raw is None:
        return ()
    if not isinstance(raw, (list, tuple)):
        return ()
    if not raw:
        return ()

    first = raw[0]
    if isinstance(first, (int, float)):
        try:
            return tuple(float(value) for value in raw)
        except (TypeError, ValueError):
            return ()

    coords: list[float] = []
    for point in raw:
        if isinstance(point, dict) and "x" in point and "y" in point:
            try:
                coords.extend((float(point["x"]), float(point["y"])))
            except (TypeError, ValueError):
                return ()
            continue
        x = getattr(point, "x", None)
        y = getattr(point, "y", None)
        if x is not None and y is not None:
            try:
                coords.extend((float(x), float(y)))
            except (TypeError, ValueError):
                return ()
            continue
        if isinstance(point, (list, tuple)) and len(point) >= 2:
            try:
                coords.extend((float(point[0]), float(point[1])))
            except (TypeError, ValueError):
                return ()
            continue
        return ()
    return tuple(coords)


def _table_text(table: Any) -> str | None:
    cells = getattr(table, "cells", None) or ()
    parts = [str(getattr(cell, "content", "")).strip() for cell in cells]
    joined = " ".join(part for part in parts if part)
    return joined or None


def _optional_confidence(value: Any) -> float | None:
    if value is None:
        return None
    try:
        confidence = float(value)
    except (TypeError, ValueError):
        return None
    return min(max(confidence, 0.0), 1.0)


def _map_http_error(error: HttpResponseError) -> PermanentJobError | RetryableJobError:
    status_code = error.status_code
    message = str(error).lower()
    if _is_too_large(status_code, message):
        return PermanentJobError("Azure rejected the document as too large.")
    if status_code in _RETRYABLE_STATUS_CODES:
        return RetryableJobError("Azure layout provider returned a transient error.")
    if status_code in _PERMANENT_STATUS_CODES:
        return PermanentJobError("Azure layout rejected the document or credentials.")
    if status_code is not None and 400 <= status_code < 500:
        return PermanentJobError("Azure layout rejected the document or credentials.")
    return RetryableJobError("Azure layout returned an unexpected HTTP error.")


def _is_too_large(status_code: int | None, message: str) -> bool:
    if status_code == 413:
        return True
    return any(marker in message for marker in _TOO_LARGE_MARKERS)
