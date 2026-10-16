"""Math-style Azure inch bbox → PyMuPDF clip helpers.

Math maps Azure polygons directly to inches, then ``inch × 72`` into PDF points
before clipping. Normalized 0..1 boxes are kept for FE highlight contracts only.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import pymupdf

from app.schemas.exam_imports import BoundingBox

logger = logging.getLogger(__name__)

# Azure Layout uses inches; PyMuPDF uses points (72 dpi) — same as Math/pdf_images.py
INCH_TO_POINT = 72.0

_AZURE_BBOX_INCHES_KEY = "azure_bbox_inches"
_AZURE_PAGE_WIDTH_KEY = "azure_page_width"
_AZURE_PAGE_HEIGHT_KEY = "azure_page_height"


@dataclass(frozen=True, slots=True)
class InchBBox:
    """Axis-aligned box in Azure page units (inches for PDF)."""

    x0: float
    y0: float
    x1: float
    y1: float


def polygon_to_inch_bbox(polygon: tuple[float, ...]) -> InchBBox | None:
    """Convert Azure polygon ``x,y,x,y,...`` to an inch bbox like Math."""
    if len(polygon) < 4:
        return None
    xs = polygon[0::2]
    ys = polygon[1::2]
    if not xs or not ys:
        return None
    return InchBBox(x0=min(xs), y0=min(ys), x1=max(xs), y1=max(ys))


def inch_bbox_to_normalized(
    inch: InchBBox,
    page_width: float,
    page_height: float,
) -> BoundingBox | None:
    """Map inch bbox to normalized 0..1 for FE / result.json contracts."""
    if page_width <= 0 or page_height <= 0:
        return None
    x0 = inch.x0 / page_width
    y0 = inch.y0 / page_height
    x1 = inch.x1 / page_width
    y1 = inch.y1 / page_height
    x0 = min(max(x0, 0.0), 1.0)
    y0 = min(max(y0, 0.0), 1.0)
    x1 = min(max(x1, 0.0), 1.0)
    y1 = min(max(y1, 0.0), 1.0)
    width = min(x1 - x0, 1.0 - x0)
    height = min(y1 - y0, 1.0 - y0)
    if width <= 0 or height <= 0:
        return None
    try:
        return BoundingBox(x=x0, y=y0, width=width, height=height)
    except ValueError:
        logger.warning("Inch bbox failed normalized validation")
        return None


def normalize_polygon(
    polygon: tuple[float, ...],
    page_width: float,
    page_height: float,
) -> BoundingBox | None:
    """Polygon → inch bbox → normalized BoundingBox (FE contract)."""
    inch = polygon_to_inch_bbox(polygon)
    if inch is None:
        return None
    return inch_bbox_to_normalized(inch, page_width, page_height)


def azure_bbox_metadata(
    inch: InchBBox,
    *,
    page_width: float,
    page_height: float,
) -> dict[str, Any]:
    """Metadata persisted on blocks for Math-style PDF crops."""
    return {
        _AZURE_BBOX_INCHES_KEY: {
            "x0": inch.x0,
            "y0": inch.y0,
            "x1": inch.x1,
            "y1": inch.y1,
        },
        _AZURE_PAGE_WIDTH_KEY: page_width,
        _AZURE_PAGE_HEIGHT_KEY: page_height,
    }


def inch_bbox_from_metadata(metadata: dict[str, Any] | None) -> InchBBox | None:
    """Convert crop metadata into a bounding box in inches."""
    if not metadata:
        return None
    raw = metadata.get(_AZURE_BBOX_INCHES_KEY)
    if not isinstance(raw, dict):
        return None
    try:
        return InchBBox(
            x0=float(raw["x0"]),
            y0=float(raw["y0"]),
            x1=float(raw["x1"]),
            y1=float(raw["y1"]),
        )
    except (KeyError, TypeError, ValueError):
        return None


def inch_bbox_from_normalized(
    bbox: BoundingBox,
    page_width: float,
    page_height: float,
) -> InchBBox | None:
    """Reconstruct inch bbox from normalized values (test / legacy fallback)."""
    if page_width <= 0 or page_height <= 0:
        return None
    return InchBBox(
        x0=bbox.x * page_width,
        y0=bbox.y * page_height,
        x1=(bbox.x + bbox.width) * page_width,
        y1=(bbox.y + bbox.height) * page_height,
    )


def inch_bbox_from_normalized_page_rect(
    bbox: BoundingBox,
    page: pymupdf.Page,
) -> InchBBox | None:
    """Fallback when Azure inch metadata is missing (unit tests, legacy blocks)."""
    rect = page.rect
    if rect.width <= 0 or rect.height <= 0:
        return None
    return InchBBox(
        x0=bbox.x * rect.width / INCH_TO_POINT,
        y0=bbox.y * rect.height / INCH_TO_POINT,
        x1=(bbox.x + bbox.width) * rect.width / INCH_TO_POINT,
        y1=(bbox.y + bbox.height) * rect.height / INCH_TO_POINT,
    )


def resolve_inch_bbox(
    *,
    metadata: dict[str, Any] | None,
    normalized: BoundingBox | None,
) -> InchBBox | None:
    """Prefer stored Azure inch bbox; fall back to denormalizing with page size."""
    inch = inch_bbox_from_metadata(metadata)
    if inch is not None:
        return inch
    if normalized is None or not metadata:
        return None
    page_width = metadata.get(_AZURE_PAGE_WIDTH_KEY)
    page_height = metadata.get(_AZURE_PAGE_HEIGHT_KEY)
    if page_width is None or page_height is None:
        return None
    return inch_bbox_from_normalized(
        normalized,
        float(page_width),
        float(page_height),
    )


def resolve_inch_bbox_for_crop(
    *,
    page: pymupdf.Page,
    metadata: dict[str, Any] | None,
    normalized: BoundingBox | None,
) -> InchBBox | None:
    """Resolve inch bbox for PDF clip; prefer Azure metadata like Math."""
    inch = resolve_inch_bbox(metadata=metadata, normalized=normalized)
    if inch is not None:
        return inch
    if normalized is None:
        return None
    return inch_bbox_from_normalized_page_rect(normalized, page)


def clip_rect_from_inch_bbox(page: pymupdf.Page, inch: InchBBox) -> pymupdf.Rect | None:
    """Math-style clip: inch coordinates × 72, intersected with the page rect."""
    rect = pymupdf.Rect(
        inch.x0 * INCH_TO_POINT,
        inch.y0 * INCH_TO_POINT,
        inch.x1 * INCH_TO_POINT,
        inch.y1 * INCH_TO_POINT,
    )
    clip = rect & page.rect
    if clip.is_empty or clip.width < 2 or clip.height < 2:
        return None
    return clip


def clip_rect_from_page_points(
    page: pymupdf.Page, inch: InchBBox
) -> pymupdf.Rect | None:
    """Alias for clip_rect_from_inch_bbox (Azure inch → PDF points)."""
    return clip_rect_from_inch_bbox(page, inch)


def inch_bbox_to_page_image_pixels(
    inch: InchBBox,
    image_width: int,
    image_height: int,
    *,
    page_width_inches: float,
    page_height_inches: float,
) -> tuple[int, int, int, int] | None:
    """Map inch bbox to pixel crop on a full-page preview PNG (96 DPI render)."""
    if (
        image_width < 1
        or image_height < 1
        or page_width_inches <= 0
        or page_height_inches <= 0
    ):
        return None
    left = int(inch.x0 / page_width_inches * image_width)
    top = int(inch.y0 / page_height_inches * image_height)
    right = int(inch.x1 / page_width_inches * image_width)
    bottom = int(inch.y1 / page_height_inches * image_height)
    left = max(0, min(left, image_width - 1))
    top = max(0, min(top, image_height - 1))
    right = max(left + 1, min(right, image_width))
    bottom = max(top + 1, min(bottom, image_height))
    if right <= left or bottom <= top:
        return None
    return left, top, right, bottom
