"""Attach Pix2Tex LaTeX candidates to Azure-classified formula blocks."""

from __future__ import annotations

import io
import logging
from typing import Protocol

from PIL import Image, UnidentifiedImageError

from app.core.config import get_settings
from app.core.exceptions import PermanentJobError, RetryableJobError
from app.schemas.exam_imports import (
    BlockType,
    BoundingBox,
    Candidate,
    CandidateSource,
)
from app.services.exam_import_stages import (
    ExtractedBlock,
    FormulaCandidateAssignment,
    PreviewDocument,
    RawExtraction,
    SourceDocument,
)

logger = logging.getLogger(__name__)

_CROP_PADDING_RATIO = 0.03


class FormulaImageRecognizer(Protocol):
    """Minimal client surface required by Pix2TexFormulaExtractor."""

    async def recognize(self, image_bytes: bytes) -> str: ...


class Pix2TexFormulaExtractor:
    """OCR formula regions that do not already have a valid OMML candidate.

    Azure layout (on the canonical PDF preview) decides which regions are
    formulas. Tables, figures, and generic images are not sent to Pix2Tex.
    Azure formula blocks still go through Pix2Tex so later risk rules can
    detect source conflict. Each formula is cropped from the page image using
    its normalized bbox; missing bbox does not fall back to the full page.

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
    ) -> list[FormulaCandidateAssignment]:
        """Produce Pix2Tex assignments keyed by extractor ``source_id``.

        Args:
            source: Original document; unused for image selection because
                Pix2Tex only reads Azure formula regions on the preview.
            preview: Canonical preview whose ``page_images`` feed formula OCR.
            extraction: Blocks from Azure or DOCX extractors.

        Returns:
            Assignments for formula blocks that Pix2Tex could read.

        Raises:
            RetryableJobError: Propagated from the recognizer on timeout.
            PermanentJobError: Propagated when Pix2Tex is not configured.
        """
        del source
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

        for block in extraction.blocks:
            if block.kind != BlockType.FORMULA:
                if block.kind in {BlockType.IMAGE, BlockType.TABLE}:
                    skipped_non_formula += 1
                continue
            if _has_omml_candidate(block):
                skipped_omml += 1
                continue
            page_image = _page_image(preview, block.page_number)
            if page_image is None:
                skipped_no_image += 1
                logger.warning(
                    "Skipping Pix2Tex missing image source_id=%s kind=%s "
                    "page_number=%s",
                    block.source_id,
                    block.kind,
                    block.page_number,
                )
                continue
            crop = _crop_formula_image(page_image, block.bbox, block.source_id)
            if crop is None:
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
            "skipped_too_large=%s skipped_empty_latex=%s skipped_non_formula=%s",
            len(assignments),
            len(extraction.blocks),
            skipped_omml,
            skipped_no_image,
            skipped_no_bbox,
            skipped_too_large,
            skipped_empty_latex,
            skipped_non_formula,
        )
        return assignments

    async def _recognize_block(
        self,
        block: ExtractedBlock,
        image: bytes,
    ) -> FormulaCandidateAssignment | None:
        try:
            latex = await self._client.recognize(image)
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

        if not latex:
            logger.warning(
                "Pix2Tex returned empty LaTeX source_id=%s",
                block.source_id,
            )
            return None
        return FormulaCandidateAssignment(
            source_block_id=block.source_id,
            candidate=Candidate(source=CandidateSource.PIX2TEX, value=latex),
        )


def _has_omml_candidate(block: ExtractedBlock) -> bool:
    candidate = block.candidate
    if candidate is None:
        return False
    return candidate.source == CandidateSource.OMML or candidate.source == "omml"


def _page_image(preview: PreviewDocument, page_number: int) -> bytes | None:
    index = page_number - 1
    if index < 0 or index >= len(preview.page_images):
        return None
    image = preview.page_images[index]
    return image or None


def _crop_formula_image(
    page_png: bytes,
    bbox: BoundingBox | None,
    source_id: str,
) -> bytes | None:
    """Crop a formula region from a page PNG using a normalized bbox.

    Args:
        page_png: Encoded preview page image.
        bbox: Formula region in 0..1 page coordinates.
        source_id: Extractor block id for logs.

    Returns:
        PNG bytes of the padded crop, or None when the region cannot be cropped.
    """
    if bbox is None:
        logger.warning(
            "Skipping Pix2Tex missing bbox source_id=%s",
            source_id,
        )
        return None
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
            left_n = max(0.0, bbox.x - _CROP_PADDING_RATIO)
            top_n = max(0.0, bbox.y - _CROP_PADDING_RATIO)
            right_n = min(1.0, bbox.x + bbox.width + _CROP_PADDING_RATIO)
            bottom_n = min(1.0, bbox.y + bbox.height + _CROP_PADDING_RATIO)
            left = int(left_n * width)
            top = int(top_n * height)
            right = min(width, max(left + 1, int(right_n * width)))
            bottom = min(height, max(top + 1, int(bottom_n * height)))
            if right <= left or bottom <= top:
                logger.warning(
                    "Skipping Pix2Tex empty crop source_id=%s",
                    source_id,
                )
                return None
            cropped = rgb.crop((left, top, right, bottom))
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
