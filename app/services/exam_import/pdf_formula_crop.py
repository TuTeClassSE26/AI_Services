"""Crop formula regions from canonical preview PDF via PyMuPDF (2× matrix).

All pymupdf work runs on the shared preview-generator executor.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

import pymupdf

from app.services.exam_import.preview_generator import _PYMUPDF_EXECUTOR

if TYPE_CHECKING:
    from app.schemas.exam_imports import BoundingBox

logger = logging.getLogger(__name__)

_CROP_PADDING_RATIO = 0.06
_FORMULA_MATRIX = pymupdf.Matrix(2, 2)


def crop_formula_from_pdf_sync(
    pdf_bytes: bytes,
    page_number: int,
    bbox: BoundingBox,
    source_id: str,
) -> bytes | None:
    """Clip a normalized 0..1 bbox from a PDF page at Matrix(2,2).

    Must run on ``_PYMUPDF_EXECUTOR``.
    """
    if not pdf_bytes:
        return None
    index = page_number - 1
    if index < 0:
        return None
    try:
        document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as error:  # noqa: BLE001 — keep OCR path resilient
        logger.warning(
            "Pix2Tex PDF open failed source_id=%s error_type=%s",
            source_id,
            type(error).__name__,
        )
        return None
    try:
        if index >= document.page_count:
            logger.warning(
                "Pix2Tex PDF page out of range source_id=%s page=%s count=%s",
                source_id,
                page_number,
                document.page_count,
            )
            return None
        page = document.load_page(index)
        rect = page.rect
        if rect.width <= 0 or rect.height <= 0:
            return None
        left = max(0.0, (bbox.x - _CROP_PADDING_RATIO) * rect.width)
        top = max(0.0, (bbox.y - _CROP_PADDING_RATIO) * rect.height)
        right = min(rect.width, (bbox.x + bbox.width + _CROP_PADDING_RATIO) * rect.width)
        bottom = min(
            rect.height,
            (bbox.y + bbox.height + _CROP_PADDING_RATIO) * rect.height,
        )
        if right <= left or bottom <= top:
            logger.warning(
                "Pix2Tex PDF empty clip source_id=%s",
                source_id,
            )
            return None
        clip = pymupdf.Rect(left, top, right, bottom)
        pixmap = page.get_pixmap(matrix=_FORMULA_MATRIX, clip=clip, alpha=False)
        if pixmap.width < 1 or pixmap.height < 1:
            return None
        return pixmap.tobytes("png")
    except Exception as error:  # noqa: BLE001
        logger.warning(
            "Pix2Tex PDF crop failed source_id=%s error_type=%s",
            source_id,
            type(error).__name__,
        )
        return None
    finally:
        document.close()


async def crop_formula_from_pdf(
    pdf_bytes: bytes,
    page_number: int,
    bbox: BoundingBox,
    source_id: str,
) -> bytes | None:
    """Async wrapper that serializes through the pymupdf executor."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        _PYMUPDF_EXECUTOR,
        crop_formula_from_pdf_sync,
        pdf_bytes,
        page_number,
        bbox,
        source_id,
    )
