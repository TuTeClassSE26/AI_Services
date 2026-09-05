"""Unit tests for Math-style Azure inch bbox geometry."""

from __future__ import annotations

import pymupdf
import pytest

from app.schemas.exam_imports import BoundingBox
from app.services.exam_import.azure_crop_geometry import (
    INCH_TO_POINT,
    InchBBox,
    azure_bbox_metadata,
    clip_rect_from_inch_bbox,
    inch_bbox_to_normalized,
    normalize_polygon,
    polygon_to_inch_bbox,
    resolve_inch_bbox_for_crop,
)


def test_polygon_to_inch_bbox_matches_math_min_max() -> None:
    inch = polygon_to_inch_bbox((1.0, 2.0, 4.0, 2.0, 4.0, 5.0, 1.0, 5.0))
    assert inch == InchBBox(x0=1.0, y0=2.0, x1=4.0, y1=5.0)


def test_normalize_polygon_equivalent_to_inch_over_page_size() -> None:
    polygon = (1.0, 2.0, 4.0, 2.0, 4.0, 5.0, 1.0, 5.0)
    bbox = normalize_polygon(polygon, 8.5, 11.0)
    assert bbox is not None
    assert bbox.x == pytest.approx(1.0 / 8.5)
    assert bbox.y == pytest.approx(2.0 / 11.0)
    assert bbox.width == pytest.approx(3.0 / 8.5)
    assert bbox.height == pytest.approx(3.0 / 11.0)


def test_clip_rect_uses_inch_times_seventy_two() -> None:
    document = pymupdf.open()
    try:
        page = document.new_page(width=8.5 * INCH_TO_POINT, height=11.0 * INCH_TO_POINT)
        inch = InchBBox(x0=1.0, y0=2.0, x1=3.0, y1=4.0)
        clip = clip_rect_from_inch_bbox(page, inch)
        assert clip is not None
        assert clip.x0 == pytest.approx(1.0 * INCH_TO_POINT)
        assert clip.y0 == pytest.approx(2.0 * INCH_TO_POINT)
        assert clip.x1 == pytest.approx(3.0 * INCH_TO_POINT)
        assert clip.y1 == pytest.approx(4.0 * INCH_TO_POINT)
    finally:
        document.close()


def test_resolve_inch_bbox_for_crop_prefers_metadata() -> None:
    document = pymupdf.open()
    try:
        page = document.new_page(width=612, height=792)
        metadata = azure_bbox_metadata(
            InchBBox(x0=1.0, y0=1.0, x1=2.0, y1=2.0),
            page_width=8.5,
            page_height=11.0,
        )
        normalized = BoundingBox(x=0.5, y=0.5, width=0.4, height=0.4)
        inch = resolve_inch_bbox_for_crop(
            page=page,
            metadata=metadata,
            normalized=normalized,
        )
        assert inch == InchBBox(x0=1.0, y0=1.0, x1=2.0, y1=2.0)
    finally:
        document.close()


def test_inch_bbox_to_normalized_clamps_to_page() -> None:
    bbox = inch_bbox_to_normalized(
        InchBBox(x0=0.0, y0=0.0, x1=8.5, y1=11.0),
        8.5,
        11.0,
    )
    assert bbox is not None
    assert bbox.width == 1.0
    assert bbox.height == 1.0
