"""Crop figure/table/formula regions from preview PDF (Math-style Matrix 2×).

Produces PNG bytes + catalog metadata for GPT assignment and S3 ``crops/`` upload.
All pymupdf work runs on the shared preview-generator executor.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

import pymupdf

from app.schemas.exam_imports import BlockType, BoundingBox, DocumentBlock
from app.services.exam_import.preview_generator import _PYMUPDF_EXECUTOR

logger = logging.getLogger(__name__)

_CROP_PADDING_RATIO = 0.06
_MEDIA_MATRIX = pymupdf.Matrix(2, 2)

MediaKind = Literal["figure", "table", "formula"]

_KIND_BY_BLOCK: dict[BlockType, MediaKind] = {
    BlockType.IMAGE: "figure",
    BlockType.TABLE: "table",
    BlockType.FORMULA: "formula",
}

_FILENAME_PREFIX: dict[MediaKind, str] = {
    "figure": "fig",
    "table": "table",
    "formula": "formula",
}


@dataclass(frozen=True, slots=True)
class CroppedMedia:
    """One cropped media asset ready for GPT metadata and S3 upload."""

    filename: str
    kind: MediaKind
    page_number: int
    block_id: UUID
    png_bytes: bytes
    nearest_text: str | None = None
    y0: float = 0.0


def _clip_bbox_to_page(
    page: pymupdf.Page,
    bbox: BoundingBox,
) -> pymupdf.Rect | None:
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
        return None
    clip = pymupdf.Rect(left, top, right, bottom)
    if clip.is_empty or clip.width < 2 or clip.height < 2:
        return None
    return clip


def _nearest_text(
    page_number: int,
    y0: float,
    blocks: list[DocumentBlock],
) -> str | None:
    same_page = [
        block
        for block in blocks
        if block.page_number == page_number
        and block.block_type == BlockType.TEXT
        and (block.text or "").strip()
        and block.bbox is not None
    ]
    if not same_page:
        # Fall back to any text block on the page without requiring bbox.
        plain = [
            block
            for block in blocks
            if block.page_number == page_number
            and block.block_type == BlockType.TEXT
            and (block.text or "").strip()
        ]
        if not plain:
            return None
        return plain[0].text.strip() if plain[0].text else None

    above = [block for block in same_page if block.bbox is not None and block.bbox.y <= y0]
    candidates = above if above else same_page
    nearest = min(
        candidates,
        key=lambda block: abs((block.bbox.y if block.bbox else 0.0) - y0),
    )
    return (nearest.text or "").strip() or None


def _crop_one(
    page: pymupdf.Page,
    bbox: BoundingBox,
    source_id: str,
) -> bytes | None:
    clip = _clip_bbox_to_page(page, bbox)
    if clip is None:
        logger.warning("Media crop empty clip source_id=%s", source_id)
        return None
    try:
        pixmap = page.get_pixmap(matrix=_MEDIA_MATRIX, clip=clip, alpha=False)
    except Exception as error:  # noqa: BLE001 — keep catalog resilient
        logger.warning(
            "Media crop pixmap failed source_id=%s error_type=%s",
            source_id,
            type(error).__name__,
        )
        return None
    if pixmap.width < 1 or pixmap.height < 1:
        return None
    return pixmap.tobytes("png")


def crop_media_catalog_sync(
    pdf_bytes: bytes,
    blocks: list[DocumentBlock],
) -> list[CroppedMedia]:
    """Crop IMAGE/TABLE/FORMULA blocks with bbox; annotate ``crop_filename``.

    Must run on ``_PYMUPDF_EXECUTOR``. Numbering follows reading order (page, y).
    """
    if not pdf_bytes or not blocks:
        return []

    media_blocks = [
        block
        for block in blocks
        if block.block_type in _KIND_BY_BLOCK and block.bbox is not None
    ]
    media_blocks.sort(
        key=lambda block: (
            block.page_number,
            block.bbox.y if block.bbox else 0.0,
            block.bbox.x if block.bbox else 0.0,
        )
    )
    if not media_blocks:
        return []

    try:
        document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as error:  # noqa: BLE001
        logger.warning(
            "Media crop PDF open failed error_type=%s",
            type(error).__name__,
        )
        return []

    cropped: list[CroppedMedia] = []
    counters: dict[MediaKind, int] = {"figure": 0, "table": 0, "formula": 0}

    try:
        for block in media_blocks:
            assert block.bbox is not None
            kind = _KIND_BY_BLOCK[block.block_type]
            page_index = block.page_number - 1
            if page_index < 0 or page_index >= document.page_count:
                logger.warning(
                    "Media crop page out of range block_id=%s page=%s count=%s",
                    block.block_id,
                    block.page_number,
                    document.page_count,
                )
                continue
            page = document.load_page(page_index)
            png_bytes = _crop_one(page, block.bbox, str(block.block_id))
            if not png_bytes:
                continue

            counters[kind] += 1
            filename = f"{_FILENAME_PREFIX[kind]}_{counters[kind]}.png"
            nearest = _nearest_text(block.page_number, block.bbox.y, blocks)
            if not nearest and block.text:
                nearest = block.text.strip() or None

            block.metadata["crop_filename"] = filename
            cropped.append(
                CroppedMedia(
                    filename=filename,
                    kind=kind,
                    page_number=block.page_number,
                    block_id=block.block_id,
                    png_bytes=png_bytes,
                    nearest_text=nearest,
                    y0=block.bbox.y,
                )
            )
    finally:
        document.close()

    logger.info(
        "Media crop catalog built count=%s figures=%s tables=%s formulas=%s",
        len(cropped),
        counters["figure"],
        counters["table"],
        counters["formula"],
    )
    return cropped


async def crop_media_catalog(
    pdf_bytes: bytes,
    blocks: list[DocumentBlock],
) -> list[CroppedMedia]:
    """Async wrapper that serializes through the pymupdf executor."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        _PYMUPDF_EXECUTOR,
        crop_media_catalog_sync,
        pdf_bytes,
        blocks,
    )
