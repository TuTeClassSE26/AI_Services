"""Crop a diagram region from an original raster image using Pillow."""

from __future__ import annotations

import logging
from io import BytesIO

from PIL import Image

from app.services.content_processing.image_geometry import PixelRect

logger = logging.getLogger(__name__)


def crop_png(image_bytes: bytes, rect: PixelRect) -> bytes:
    """Crop ``rect`` from ``image_bytes`` and return PNG bytes.

    Args:
        image_bytes: Original image (any Pillow-supported format).
        rect: Pixel rectangle already clipped to the image by the caller, or
            this function will clip again against the loaded size.

    Returns:
        PNG-encoded crop. Empty bytes if the image cannot be opened or the
        rectangle is empty after clipping.

    Raises:
        OSError: Pillow cannot identify the image format.
    """
    with Image.open(BytesIO(image_bytes)) as image:
        rgb = image.convert("RGB")
        clipped = _clip_rect(rect, rgb.width, rgb.height)
        if clipped is None:
            logger.warning(
                "Diagram crop skipped; empty rectangle after clip "
                "image_size=%sx%s rect=(%s,%s)-(%s,%s)",
                rgb.width,
                rgb.height,
                rect.x0,
                rect.y0,
                rect.x1,
                rect.y1,
            )
            return b""
        cropped = rgb.crop((clipped.x0, clipped.y0, clipped.x1, clipped.y1))
        buffer = BytesIO()
        cropped.save(buffer, format="PNG")
        return buffer.getvalue()


def image_size(image_bytes: bytes) -> tuple[int, int]:
    """Return ``(width, height)`` of the original image."""
    with Image.open(BytesIO(image_bytes)) as image:
        return image.width, image.height


def _clip_rect(rect: PixelRect, width: int, height: int) -> PixelRect | None:
    x0 = max(0, min(rect.x0, width))
    y0 = max(0, min(rect.y0, height))
    x1 = max(0, min(rect.x1, width))
    y1 = max(0, min(rect.y1, height))
    if x1 <= x0 or y1 <= y0:
        return None
    return PixelRect(x0=x0, y0=y0, x1=x1, y1=y1)
