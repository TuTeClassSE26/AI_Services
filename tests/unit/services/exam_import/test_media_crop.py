"""Unit tests for Math-style media crop catalog."""

from uuid import uuid4

import pymupdf
import pytest
from app.schemas.exam_imports import BlockType, BoundingBox, DocumentBlock
from app.services.exam_import.media_crop import (
    crop_media_catalog,
    crop_media_catalog_sync,
)


def _make_pdf_bytes(*, width: float = 200, height: float = 300) -> bytes:
    document = pymupdf.open()
    try:
        page = document.new_page(width=width, height=height)
        page.draw_rect(
            pymupdf.Rect(20, 40, 100, 120), color=(0, 0, 0), fill=(0.8, 0.8, 0.8)
        )
        page.insert_text((20, 160), "Câu 1: Theo hình")
        return document.tobytes()
    finally:
        document.close()


def test_crop_media_catalog_names_by_kind_and_reading_order() -> None:
    pdf_bytes = _make_pdf_bytes()
    text = DocumentBlock(
        page_number=1,
        block_type=BlockType.TEXT,
        text="Câu 1: Theo hình",
        bbox=BoundingBox(x=0.05, y=0.5, width=0.4, height=0.05),
    )
    image = DocumentBlock(
        page_number=1,
        block_type=BlockType.IMAGE,
        text="[image]",
        bbox=BoundingBox(x=0.1, y=0.15, width=0.35, height=0.25),
    )
    table = DocumentBlock(
        page_number=1,
        block_type=BlockType.TABLE,
        text="| a | b |",
        bbox=BoundingBox(x=0.1, y=0.7, width=0.5, height=0.15),
    )
    formula = DocumentBlock(
        page_number=1,
        block_type=BlockType.FORMULA,
        text="x^2",
        bbox=BoundingBox(x=0.5, y=0.2, width=0.2, height=0.08),
    )

    crops = crop_media_catalog_sync(pdf_bytes, [text, table, formula, image])

    assert [crop.filename for crop in crops] == [
        "fig_1.png",
        "formula_1.png",
        "table_1.png",
    ]
    assert image.metadata["crop_filename"] == "fig_1.png"
    assert table.metadata["crop_filename"] == "table_1.png"
    assert formula.metadata["crop_filename"] == "formula_1.png"
    assert all(crop.png_bytes.startswith(b"\x89PNG") for crop in crops)
    assert crops[0].nearest_text is not None


def test_crop_media_catalog_skips_blocks_without_bbox() -> None:
    pdf_bytes = _make_pdf_bytes()
    blocks = [
        DocumentBlock(
            page_number=1,
            block_type=BlockType.IMAGE,
            text="[image]",
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TABLE,
            text="table",
            bbox=BoundingBox(x=0.1, y=0.2, width=0.3, height=0.2),
        ),
    ]

    crops = crop_media_catalog_sync(pdf_bytes, blocks)

    assert len(crops) == 1
    assert crops[0].filename == "table_1.png"
    assert blocks[0].metadata.get("crop_filename") is None


def test_crop_media_catalog_empty_pdf_returns_empty() -> None:
    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.IMAGE,
        bbox=BoundingBox(x=0.1, y=0.1, width=0.2, height=0.2),
    )
    assert crop_media_catalog_sync(b"not-a-pdf", [block]) == []


@pytest.mark.asyncio
async def test_crop_media_catalog_async_wrapper() -> None:
    pdf_bytes = _make_pdf_bytes()
    block = DocumentBlock(
        block_id=uuid4(),
        page_number=1,
        block_type=BlockType.IMAGE,
        bbox=BoundingBox(x=0.1, y=0.15, width=0.3, height=0.2),
    )
    crops = await crop_media_catalog(pdf_bytes, [block])
    assert len(crops) == 1
    assert crops[0].filename == "fig_1.png"
