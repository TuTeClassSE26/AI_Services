"""Crop formula regions from canonical preview PDF via PyMuPDF (Math-style).

Azure inch bbox × 72 → PyMuPDF Rect, Matrix(2,2) pixmap. All pymupdf work runs
on the shared preview-generator executor.
"""

from __future__ import annotations

import asyncio
import logging
from functools import partial
from typing import Any

import pymupdf

from app.schemas.exam_imports import BoundingBox
from app.services.exam_import.azure_crop_geometry import (
    clip_rect_from_inch_bbox,
    resolve_inch_bbox_for_crop,
)
from app.services.exam_import.preview_generator import _PYMUPDF_EXECUTOR

logger = logging.getLogger(__name__)

_FORMULA_MATRIX = pymupdf.Matrix(2, 2)


def crop_formula_from_pdf_sync(
    pdf_bytes: bytes,
    page_number: int,
    bbox: BoundingBox,
    source_id: str,
    *,
    metadata: dict[str, Any] | None = None,
) -> bytes | None:
    """Clip an Azure inch bbox from a PDF page at Matrix(2,2) like Math.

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
        inch = resolve_inch_bbox_for_crop(
            page=page,
            metadata=metadata,
            normalized=bbox,
        )
        if inch is None:
            logger.warning(
                "Pix2Tex PDF missing inch bbox source_id=%s",
                source_id,
            )
            return None
        clip = clip_rect_from_inch_bbox(page, inch)
        if clip is None:
            logger.warning(
                "Pix2Tex PDF empty clip source_id=%s",
                source_id,
            )
            return None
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
    *,
    metadata: dict[str, Any] | None = None,
) -> bytes | None:
    """Async wrapper that serializes through the pymupdf executor."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        _PYMUPDF_EXECUTOR,
        partial(
            crop_formula_from_pdf_sync,
            pdf_bytes,
            page_number,
            bbox,
            source_id,
            metadata=metadata,
        ),
    )
