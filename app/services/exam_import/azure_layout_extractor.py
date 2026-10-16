"""Map Azure layout DTO output to provider-neutral RawExtraction."""

from __future__ import annotations

import logging
from typing import Protocol

from app.clients.azure_document_client import (
    AzureLayoutPage,
    AzureLayoutResult,
    flatten_polygon,
)
from app.core.exceptions import PermanentJobError
from app.schemas.exam_imports import (
    BlockType,
    Candidate,
    CandidateSource,
    SourceDocumentType,
)
from app.services.exam_import.azure_crop_geometry import (
    azure_bbox_metadata,
    normalize_polygon,
    polygon_to_inch_bbox,
)
from app.services.exam_import_stages import (
    ExtractedBlock,
    PreviewDocument,
    RawExtraction,
    SourceDocument,
)

logger = logging.getLogger(__name__)

_KIND_TO_BLOCK_TYPE: dict[str, BlockType] = {
    "text": BlockType.TEXT,
    "formula": BlockType.FORMULA,
    "image": BlockType.IMAGE,
    "table": BlockType.TABLE,
}

_PLACEHOLDER_TEXT = {
    BlockType.IMAGE: "[image]",
    BlockType.TABLE: "[table]",
    BlockType.FORMULA: "[formula]",
}


class AzureLayoutAnalyzer(Protocol):
    """Minimal client surface required by AzureLayoutExtractor."""

    async def analyze_layout(
        self,
        content: bytes,
        *,
        page_count: int | None = None,
    ) -> AzureLayoutResult:
        """Analyze document pages and return their layout blocks."""
        ...


class AzureLayoutExtractor:
    """Extract text, tables, figures, and formula regions from a PDF preview.

    Uses Math-style Azure invocation (per-page layout via the injected client).
    Bounding boxes are normalized to the canonical preview page in the range
    0..1. Low-confidence Azure candidates are kept. Azure SDK types must not
    appear on this class's return value.

    Args:
        client: Thin Azure layout client injected by the composition root.

    Raises:
        PermanentJobError: Preview is empty, Azure returned no usable blocks,
            or source type is unsupported.
        RetryableJobError: Propagated from the injected client on timeout or
            transient provider failure.
    """

    def __init__(self, client: AzureLayoutAnalyzer) -> None:
        self._client = client

    async def extract(
        self,
        source: SourceDocument,
        preview: PreviewDocument,
    ) -> RawExtraction:
        """Extract provider-neutral blocks from the canonical PDF preview.

        Args:
            source: Original uploaded bytes and declared source type.
            preview: Canonical preview the frontend will highlight against.

        Returns:
            RawExtraction whose blocks reference preview page numbers.

        Raises:
            PermanentJobError: Empty preview, empty Azure result, or
                unsupported source type.
        """
        if source.source_type not in {SourceDocumentType.PDF, SourceDocumentType.DOCX}:
            raise PermanentJobError(
                "Azure layout extractor does not support this source type."
            )
        if not preview.pdf_content or preview.page_count < 1:
            raise PermanentJobError("Canonical preview is empty.")

        layout = await self._client.analyze_layout(
            preview.pdf_content,
            page_count=preview.page_count,
        )
        pages_by_number = {
            page.page_number: page
            for page in layout.pages
            if 1 <= page.page_number <= preview.page_count
        }
        if not pages_by_number:
            raise PermanentJobError("Azure layout returned no pages.")

        blocks: list[ExtractedBlock] = []
        for index, region in enumerate(layout.regions):
            block = _block_from_region(
                region,
                pages_by_number,
                index,
                preview_page_count=preview.page_count,
            )
            if block is None:
                continue
            blocks.append(block)

        if not blocks:
            raise PermanentJobError("Azure layout returned no usable blocks.")

        logger.info(
            "Azure layout extraction produced blocks=%s page_count=%s",
            len(blocks),
            preview.page_count,
        )
        return RawExtraction(
            blocks=tuple(blocks),
            metadata={
                "page_count": preview.page_count,
                "source_file_name": source.file_name,
            },
        )


def _block_from_region(
    region: object,
    pages_by_number: dict[int, AzureLayoutPage],
    index: int,
    *,
    preview_page_count: int,
) -> ExtractedBlock | None:
    kind = getattr(region, "kind", None)
    page_number = getattr(region, "page_number", None)
    polygon = getattr(region, "polygon", None)
    if kind not in _KIND_TO_BLOCK_TYPE or page_number is None:
        logger.warning(
            "Skipping Azure region missing kind or page_number index=%s", index
        )
        return None
    page_number = int(page_number)
    if page_number < 1 or page_number > preview_page_count:
        logger.warning(
            "Skipping Azure region outside preview pages page_number=%s preview_page_count=%s index=%s",
            page_number,
            preview_page_count,
            index,
        )
        return None
    page = pages_by_number.get(int(page_number))
    if page is None:
        logger.warning(
            "Skipping Azure region for unknown page_number=%s index=%s",
            page_number,
            index,
        )
        return None
    block_type = _KIND_TO_BLOCK_TYPE[str(kind)]
    flat = flatten_polygon(polygon)
    inch = polygon_to_inch_bbox(flat)
    if inch is None:
        logger.warning(
            "Skipping Azure region with invalid polygon page_number=%s index=%s",
            page_number,
            index,
        )
        return None
    bbox = normalize_polygon(flat, page.width, page.height)
    if bbox is None:
        logger.warning(
            "Skipping Azure region with invalid bbox page_number=%s index=%s",
            page_number,
            index,
        )
        return None

    text = getattr(region, "text", None)
    candidate_value = text if text else _PLACEHOLDER_TEXT.get(block_type, "[block]")
    confidence = getattr(region, "confidence", None)
    return ExtractedBlock(
        source_id=f"azure-{int(page_number)}-{index}",
        page_number=int(page_number),
        kind=block_type,
        bbox=bbox,
        text=text,
        candidate=Candidate(
            source=CandidateSource.AZURE,
            value=candidate_value,
            confidence=confidence,
        ),
        metadata=azure_bbox_metadata(
            inch,
            page_width=page.width,
            page_height=page.height,
        ),
    )
