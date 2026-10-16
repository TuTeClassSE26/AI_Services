"""Attach Pix2Tex LaTeX candidates to Azure-classified formula blocks."""

from __future__ import annotations

import io
import logging
from collections.abc import Mapping
from typing import Protocol

from PIL import Image, UnidentifiedImageError

from app.clients.pix2tex_client import FormulaOcrResult
from app.core.config import get_settings
from app.core.exceptions import PermanentJobError, RetryableJobError
from app.schemas.exam_imports import (
    BlockType,
    Candidate,
    CandidateSource,
)
from app.services.exam_import.azure_crop_geometry import (
    inch_bbox_to_page_image_pixels,
    resolve_inch_bbox,
)
from app.services.exam_import.pdf_formula_crop import crop_formula_from_pdf
from app.services.exam_import_stages import (
    ExtractedBlock,
    FormulaCandidateAssignment,
    PreviewDocument,
    RawExtraction,
    SourceDocument,
)

logger = logging.getLogger(__name__)

_MIN_CROP_EDGE_PX = 8
_MIN_CROP_AREA_PX = 64
_WEAK_AZURE_CONFIDENCE = 0.25
_SMALL_CROP_AREA_FOR_WEAK = 400


class FormulaImageRecognizer(Protocol):
    """Minimal client surface required by Pix2TexFormulaExtractor."""

    async def recognize(self, image_bytes: bytes) -> FormulaOcrResult:
        """Recognize formula text from an image crop."""
        ...


class Pix2TexFormulaExtractor:
    """OCR formula regions that do not already have a valid OMML candidate.

    Azure layout (on the canonical PDF preview) decides which regions are
    formulas. Tables, figures, and generic images are not sent to Pix2Tex.
    Prefer PyMuPDF Matrix(2,2) crops from ``preview.pdf_content``; fall back
    to cropping the 96 DPI page PNG when PDF clip is unavailable.

    Args:
        client: Injected Pix2Tex-style recognizer.
    """

    def __init__(self, client: FormulaImageRecognizer) -> None:
        self._client = client

    async def extract(
        self,
        source: SourceDocument,
        preview: PreviewDocument,
        extraction: RawExtraction,
        formula_crops_by_source_id: (
            dict[str, bytes] | Mapping[str, bytes] | None
        ) = None,
    ) -> list[FormulaCandidateAssignment]:
        """Produce Pix2Tex assignments keyed by extractor ``source_id``.

        When ``formula_crops_by_source_id`` is provided (Math-like catalog),
        those PNG bytes are preferred over re-cropping from the preview.
        """
        del source
        crop_map = dict(formula_crops_by_source_id or {})
        if preview.page_images and len(preview.page_images) != preview.page_count:
            logger.warning(
                "Preview page_images count does not match page_count "
                "page_images=%s page_count=%s",
                len(preview.page_images),
                preview.page_count,
            )

        assignments: list[FormulaCandidateAssignment] = []
        skipped_omml = 0
        skipped_no_image = 0
        skipped_no_bbox = 0
        skipped_too_large = 0
        skipped_empty_latex = 0
        skipped_non_formula = 0
        used_catalog_crop = 0
        used_pdf_crop = 0
        used_png_crop = 0

        for block in extraction.blocks:
            if block.kind != BlockType.FORMULA:
                if block.kind in {BlockType.IMAGE, BlockType.TABLE}:
                    skipped_non_formula += 1
                continue
            if _has_omml_candidate(block):
                skipped_omml += 1
                continue
            if block.bbox is None and block.source_id not in crop_map:
                skipped_no_bbox += 1
                logger.warning(
                    "Skipping Pix2Tex missing bbox source_id=%s",
                    block.source_id,
                )
                continue

            catalog_crop = crop_map.get(block.source_id)
            if catalog_crop:
                crop, from_pdf = catalog_crop, False
                used_catalog_crop += 1
            else:
                resolved_crop, from_pdf = await _resolve_formula_crop(preview, block)
                if resolved_crop is None:
                    skipped_no_image += 1
                    logger.warning(
                        "Skipping Pix2Tex missing image source_id=%s kind=%s "
                        "page_number=%s",
                        block.source_id,
                        block.kind,
                        block.page_number,
                    )
                    continue
                crop = resolved_crop
                if from_pdf:
                    used_pdf_crop += 1
                else:
                    used_png_crop += 1
            if _should_skip_weak_or_tiny_crop(block, crop):
                skipped_no_bbox += 1
                continue
            max_image_bytes = get_settings().exam_import_pix2tex_max_image_bytes
            if len(crop) > max_image_bytes:
                skipped_too_large += 1
                logger.error(
                    "Skipping Pix2Tex image too large source_id=%s size_bytes=%s "
                    "limit_bytes=%s",
                    block.source_id,
                    len(crop),
                    max_image_bytes,
                )
                continue

            assignment = await self._recognize_block(block, crop)
            if assignment is None:
                skipped_empty_latex += 1
            else:
                assignments.append(assignment)

        logger.info(
            "Pix2Tex formula extraction produced assignments=%s blocks=%s "
            "skipped_omml=%s skipped_no_image=%s skipped_no_bbox=%s "
            "skipped_too_large=%s skipped_empty_latex=%s skipped_non_formula=%s "
            "catalog_crops=%s pdf_crops=%s png_crops=%s",
            len(assignments),
            len(extraction.blocks),
            skipped_omml,
            skipped_no_image,
            skipped_no_bbox,
            skipped_too_large,
            skipped_empty_latex,
            skipped_non_formula,
            used_catalog_crop,
            used_pdf_crop,
            used_png_crop,
        )
        return assignments

    async def _recognize_block(
        self,
        block: ExtractedBlock,
        image: bytes,
    ) -> FormulaCandidateAssignment | None:
        try:
            result = await self._client.recognize(image)
        except PermanentJobError as error:
            if "not configured" in str(error).lower():
                raise
            logger.error(
                "Pix2Tex rejected image source_id=%s error_type=%s",
                block.source_id,
                type(error).__name__,
            )
            raise
        except RetryableJobError:
            raise
        except Exception as error:
            logger.warning(
                "Pix2Tex recognizer failed source_id=%s error_type=%s",
                block.source_id,
                type(error).__name__,
            )
            raise RetryableJobError(
                "Pix2Tex recognition failed transiently."
            ) from error

        latex = (result.latex or "").strip()
        if not latex:
            logger.warning(
                "Pix2Tex returned empty LaTeX source_id=%s",
                block.source_id,
            )
            return None
        return FormulaCandidateAssignment(
            source_block_id=block.source_id,
            candidate=Candidate(
                source=CandidateSource.PIX2TEX,
                value=latex,
                confidence=result.confidence,
            ),
        )


async def _resolve_formula_crop(
    preview: PreviewDocument,
    block: ExtractedBlock,
) -> tuple[bytes | None, bool]:
    """Return (crop_bytes, from_pdf). Prefer PDF 2× clip, else page PNG."""
    bbox = block.bbox
    if bbox is None:
        return None, False
    if preview.pdf_content:
        pdf_crop = await crop_formula_from_pdf(
            preview.pdf_content,
            block.page_number,
            bbox,
            block.source_id,
            metadata=block.metadata,
        )
        if pdf_crop:
            return pdf_crop, True
    page_image = _page_image(preview, block.page_number)
    if page_image is None:
        return None, False
    png_crop = _crop_formula_image(page_image, block, block.source_id)
    return png_crop, False


def _has_omml_candidate(block: ExtractedBlock) -> bool:
    candidate = block.candidate
    if candidate is None:
        return False
    return candidate.source == CandidateSource.OMML or candidate.source == "omml"


def _azure_confidence(block: ExtractedBlock) -> float | None:
    candidate = block.candidate
    if candidate is None:
        return None
    source = candidate.source
    if source != CandidateSource.AZURE and source != "azure":
        return None
    return candidate.confidence


def _should_skip_weak_or_tiny_crop(block: ExtractedBlock, crop: bytes) -> bool:
    """Skip OCR when crop is tiny, or weak Azure confidence with a small crop."""
    try:
        with Image.open(io.BytesIO(crop)) as image:
            width, height = image.size
    except (UnidentifiedImageError, OSError, ValueError):
        return True
    area = width * height
    if (
        width < _MIN_CROP_EDGE_PX
        or height < _MIN_CROP_EDGE_PX
        or area < _MIN_CROP_AREA_PX
    ):
        logger.warning(
            "Skipping Pix2Tex tiny crop source_id=%s size=%sx%s",
            block.source_id,
            width,
            height,
        )
        return True
    confidence = _azure_confidence(block)
    if (
        confidence is not None
        and confidence < _WEAK_AZURE_CONFIDENCE
        and area < _SMALL_CROP_AREA_FOR_WEAK
    ):
        logger.warning(
            "Skipping Pix2Tex weak azure crop source_id=%s confidence=%s area=%s",
            block.source_id,
            confidence,
            area,
        )
        return True
    return False


def _page_image(preview: PreviewDocument, page_number: int) -> bytes | None:
    index = page_number - 1
    if index < 0 or index >= len(preview.page_images):
        return None
    image = preview.page_images[index]
    return image or None


def _crop_formula_image(
    page_png: bytes,
    block: ExtractedBlock,
    source_id: str,
) -> bytes | None:
    """Crop a formula region from a page PNG using Azure inch bbox (Math-style)."""
    bbox = block.bbox
    if bbox is None:
        logger.warning(
            "Skipping Pix2Tex missing bbox source_id=%s",
            source_id,
        )
        return None
    metadata = block.metadata or {}
    inch = resolve_inch_bbox(metadata=metadata, normalized=bbox)
    page_width = metadata.get("azure_page_width")
    page_height = metadata.get("azure_page_height")
    try:
        with Image.open(io.BytesIO(page_png)) as image:
            rgb = image.convert("RGB")
            width, height = rgb.size
            if width < 1 or height < 1:
                logger.warning(
                    "Skipping Pix2Tex empty crop source_id=%s",
                    source_id,
                )
                return None
            if inch is not None and page_width and page_height:
                pixels = inch_bbox_to_page_image_pixels(
                    inch,
                    width,
                    height,
                    page_width_inches=float(page_width),
                    page_height_inches=float(page_height),
                )
            else:
                left = int(bbox.x * width)
                top = int(bbox.y * height)
                right = min(width, max(left + 1, int((bbox.x + bbox.width) * width)))
                bottom = min(height, max(top + 1, int((bbox.y + bbox.height) * height)))
                pixels = (left, top, right, bottom)
            if pixels is None:
                logger.warning(
                    "Skipping Pix2Tex empty crop source_id=%s",
                    source_id,
                )
                return None
            left, top, right, bottom = pixels
            cropped = rgb.crop((left, top, right, bottom))
            crop_w, crop_h = cropped.size
            if (
                crop_w < _MIN_CROP_EDGE_PX
                or crop_h < _MIN_CROP_EDGE_PX
                or (crop_w * crop_h) < _MIN_CROP_AREA_PX
            ):
                logger.warning(
                    "Skipping Pix2Tex tiny crop source_id=%s size=%sx%s",
                    source_id,
                    crop_w,
                    crop_h,
                )
                return None
            buffer = io.BytesIO()
            cropped.save(buffer, format="PNG")
            payload = buffer.getvalue()
    except (UnidentifiedImageError, OSError, ValueError) as error:
        logger.warning(
            "Skipping Pix2Tex crop failed source_id=%s error_type=%s",
            source_id,
            type(error).__name__,
        )
        return None
    if not payload:
        logger.warning(
            "Skipping Pix2Tex empty crop source_id=%s",
            source_id,
        )
        return None
    return payload
