"""Polygon helpers for Mathpix ``cnt`` coordinates on raster images.

Does not assume a rectangle or exactly four vertices. Callers can later replace
the axis-aligned bounding box with a tighter crop without changing processors.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PixelRect:
    """Inclusive-exclusive pixel rectangle ``(x0, y0) → (x1, y1)``."""

    x0: int
    y0: int
    x1: int
    y1: int

    @property
    def width(self) -> int:
        """Return the image width in pixels."""
        return max(0, self.x1 - self.x0)

    @property
    def height(self) -> int:
        """Return the image height in pixels."""
        return max(0, self.y1 - self.y0)


def polygon_to_aabb(
    polygon: Sequence[Sequence[float]] | Sequence[float],
    *,
    padding: int = 12,
    image_width: int | None = None,
    image_height: int | None = None,
) -> PixelRect | None:
    """Return an axis-aligned box around ``polygon``, optionally padded and clipped.

    Args:
        polygon: ``[[x, y], ...]`` points or a flat ``[x, y, x, y, ...]`` sequence.
        padding: Extra pixels on each side. Must be >= 0.
        image_width: If set, clip the box to ``[0, image_width)``.
        image_height: If set, clip the box to ``[0, image_height)``.

    Returns:
        A pixel rectangle, or ``None`` when the polygon has fewer than two
        coordinates or collapses to an empty box after clipping.
    """
    if padding < 0:
        raise ValueError("padding must be >= 0")

    points = _as_points(polygon)
    if len(points) < 2:
        return None

    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    x0 = int(min(xs)) - padding
    y0 = int(min(ys)) - padding
    x1 = int(max(xs)) + padding + 1
    y1 = int(max(ys)) + padding + 1

    if image_width is not None:
        x0 = max(0, min(x0, image_width))
        x1 = max(0, min(x1, image_width))
    if image_height is not None:
        y0 = max(0, min(y0, image_height))
        y1 = max(0, min(y1, image_height))

    if x1 <= x0 or y1 <= y0:
        return None
    return PixelRect(x0=x0, y0=y0, x1=x1, y1=y1)


def polygon_as_lists(
    polygon: Sequence[tuple[float, float]] | Sequence[Sequence[float]],
) -> list[list[float]]:
    """Serialize polygon points as JSON-friendly ``[[x, y], ...]``."""
    return [[float(point[0]), float(point[1])] for point in polygon if len(point) >= 2]


def _as_points(
    polygon: Sequence[Sequence[float]] | Sequence[float],
) -> list[tuple[float, float]]:
    if not polygon:
        return []
    first = polygon[0]
    if isinstance(first, (int, float)):
        flat = [float(value) for value in polygon]  # type: ignore[arg-type]
        if len(flat) < 4 or len(flat) % 2 != 0:
            return []
        return [(flat[index], flat[index + 1]) for index in range(0, len(flat), 2)]

    points: list[tuple[float, float]] = []
    for item in polygon:
        if not isinstance(item, Sequence) or len(item) < 2:
            return []
        try:
            points.append((float(item[0]), float(item[1])))
        except (TypeError, ValueError):
            return []
    return points
