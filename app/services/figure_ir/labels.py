"""Label placement for the figure renderers: names and numbers kept off lines, dots and each other.

A textbook figure writes a point's name in the free gap beside it, a length beside the middle
of its edge, and never lets a letter sit on a stroke. The renderers record where each label
belongs (its anchor); ``settle`` then tries positions around every anchor and keeps the one
that touches the fewest strokes, dots and labels already placed, preferring the side the
renderer asked for.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

Point = tuple[float, float]
Rect = tuple[float, float, float, float]  # left, top, right, bottom

WIDTH, HEIGHT = 800.0, 600.0
_CHAR, _NARROW, _TEXT_HEIGHT = 9.5, 4.0, 15.0


@dataclass(frozen=True)
class Anchor:
    """Where a label belongs.

    kind: ``point`` (a name beside a dot, ``at`` the dot, ``prefer`` the preferred direction),
    ``edge`` (a length beside the segment ``at``–``end``, on the side of ``prefer``), ``free``
    (a caption that may move a little around its first position ``at``) or ``fixed``.
    """

    kind: str
    at: Point
    end: Point | None = None
    prefer: Point = (1.0, -1.0)


def text_size(text: str) -> tuple[float, float]:
    """Approximate width and height of a label in the 18px textbook font."""
    # Brackets and spaces are wider than a dot in the textbook font: "A(2; 1; 1)" is ~72 px.
    width = sum(
        _NARROW if ch in "'.,:;|" else 6.5 if ch in "() " else _CHAR for ch in text
    )
    return max(width, 8.0), _TEXT_HEIGHT


def _rect(center: Point, size: tuple[float, float]) -> Rect:
    w, h = size
    return (center[0] - w / 2, center[1] - h / 2, center[0] + w / 2, center[1] + h / 2)


def _point_rect_distance(p: Point, r: Rect) -> float:
    dx = max(r[0] - p[0], 0.0, p[0] - r[2])
    dy = max(r[1] - p[1], 0.0, p[1] - r[3])
    return math.hypot(dx, dy)


def _point_segment_distance(p: Point, a: Point, b: Point) -> float:
    vx, vy = b[0] - a[0], b[1] - a[1]
    length = vx * vx + vy * vy
    t = (
        0.0
        if length < 1e-12
        else max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / length))
    )
    return math.dist(p, (a[0] + t * vx, a[1] + t * vy))


def _segment_hits_rect(a: Point, b: Point, r: Rect) -> bool:
    """Liang–Barsky: does the segment ab cross the rectangle?"""
    t0, t1 = 0.0, 1.0
    dx, dy = b[0] - a[0], b[1] - a[1]
    for p, q in (
        (-dx, a[0] - r[0]),
        (dx, r[2] - a[0]),
        (-dy, a[1] - r[1]),
        (dy, r[3] - a[1]),
    ):
        if abs(p) < 1e-12:
            if q < 0:
                return False
            continue
        t = q / p
        if p < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return False
    return True


def segment_rect_distance(a: Point, b: Point, r: Rect) -> float:
    """Distance between a segment and a rectangle (0 when they meet)."""
    if _segment_hits_rect(a, b, r):
        return 0.0
    corners = ((r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3]))
    return min(
        min(_point_segment_distance(c, a, b) for c in corners),
        _point_rect_distance(a, r),
        _point_rect_distance(b, r),
    )


def _overlap(r: Rect, s: Rect, pad: float = 2.0) -> float:
    w = min(r[2], s[2]) - max(r[0], s[0]) + pad
    h = min(r[3], s[3]) - max(r[1], s[1]) + pad
    return w * h if w > 0 and h > 0 else 0.0


class _Field:
    """Strokes, dots and placed labels a new label must keep clear of."""

    def __init__(
        self, strokes: Sequence[tuple[Point, Point]], dots: Sequence[Point]
    ) -> None:
        self.strokes = [(a, b) for a, b in strokes if math.dist(a, b) > 1e-6]
        self.dots = list(dots)
        self.placed: list[Rect] = []

    def cost(self, r: Rect) -> float:
        cost = 0.0
        if r[0] < 4 or r[1] < 4 or r[2] > WIDTH - 4 or r[3] > HEIGHT - 4:
            cost += 400.0
        grown = (r[0] - 6, r[1] - 6, r[2] + 6, r[3] + 6)
        for a, b in self.strokes:
            if max(a[0], b[0]) < grown[0] or min(a[0], b[0]) > grown[2]:
                continue
            if max(a[1], b[1]) < grown[1] or min(a[1], b[1]) > grown[3]:
                continue
            distance = segment_rect_distance(a, b, r)
            if distance < 4.0:
                cost += 60.0 + 12.0 * (4.0 - distance)
        for dot in self.dots:
            distance = _point_rect_distance(dot, r)
            if distance < 5.0:
                cost += 90.0 + 10.0 * (5.0 - distance)
        for other in self.placed:
            area = _overlap(r, other)
            if area:
                cost += 250.0 + area
        return cost


def _unit(v: Point) -> Point:
    n = math.hypot(*v)
    return (1.0, -1.0) if n < 1e-9 else (v[0] / n, v[1] / n)


def _angle_gap(a: Point, b: Point) -> float:
    return math.acos(max(-1.0, min(1.0, a[0] * b[0] + a[1] * b[1])))


def _point_candidates(
    anchor: Anchor, size: tuple[float, float]
) -> list[tuple[Point, float]]:
    prefer = _unit(anchor.prefer)
    w, h = size
    found: list[tuple[Point, float]] = []
    for gap in (6.0, 9.0, 13.0, 19.0):
        for step in range(24):
            angle = step * math.pi / 12
            d = (math.cos(angle), math.sin(angle))
            # Push the box out until its nearest side is ``gap`` from the dot.
            reach = gap + min(
                w / 2 / max(abs(d[0]), 1e-6), h / 2 / max(abs(d[1]), 1e-6)
            )
            center = (anchor.at[0] + d[0] * reach, anchor.at[1] + d[1] * reach)
            found.append((center, 9.0 * _angle_gap(d, prefer) + 1.2 * (gap - 6.0)))
    return found


def _edge_candidates(
    anchor: Anchor, size: tuple[float, float]
) -> list[tuple[Point, float]]:
    a, b = anchor.at, anchor.end or anchor.at
    along = _unit((b[0] - a[0], b[1] - a[1]))
    normal = (-along[1], along[0])
    middle = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    if normal[0] * anchor.prefer[0] + normal[1] * anchor.prefer[1] < 0:
        normal = (-normal[0], -normal[1])
    w, h = size
    half = abs(normal[0]) * w / 2 + abs(normal[1]) * h / 2
    found: list[tuple[Point, float]] = []
    for side, side_cost in ((1.0, 0.0), (-1.0, 14.0)):
        for t in (0.5, 0.42, 0.58, 0.34, 0.66, 0.26, 0.74):
            base = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            for gap in (5.0, 9.0, 14.0):
                reach = gap + half
                center = (
                    base[0] + side * normal[0] * reach,
                    base[1] + side * normal[1] * reach,
                )
                shift = math.dist(base, middle)
                found.append((center, side_cost + 0.35 * shift + 1.0 * (gap - 5.0)))
    return found


def _free_candidates(anchor: Anchor) -> list[tuple[Point, float]]:
    found: list[tuple[Point, float]] = [(anchor.at, 0.0)]
    for radius in (5.0, 9.0, 14.0, 20.0):
        for step in range(12):
            angle = step * math.pi / 6
            found.append(
                (
                    (
                        anchor.at[0] + radius * math.cos(angle),
                        anchor.at[1] + radius * math.sin(angle),
                    ),
                    1.6 * radius,
                )
            )
    return found


_ORDER = {"fixed": 0, "point": 1, "edge": 2, "free": 3}


def settle(
    labels: Sequence[tuple[str, str, Anchor]],
    strokes: Sequence[tuple[Point, Point]],
    dots: Sequence[Point],
) -> dict[str, Point]:
    """Positions (label id → center) for labels given as (id, text, anchor).

    Fixed labels keep their place and only block others; point names are placed first,
    then lengths on edges, then free captions.
    """
    field = _Field(strokes, dots)
    result: dict[str, Point] = {}
    for label_id, text, anchor in sorted(
        labels, key=lambda item: _ORDER.get(item[2].kind, 3)
    ):
        size = text_size(text)
        if anchor.kind == "fixed":
            result[label_id] = anchor.at
            field.placed.append(_rect(anchor.at, size))
            continue
        if anchor.kind == "point":
            candidates = _point_candidates(anchor, size)
        elif anchor.kind == "edge":
            candidates = _edge_candidates(anchor, size)
        else:
            candidates = _free_candidates(anchor)
        best, best_cost = candidates[0][0], math.inf
        for center, preference in candidates:
            cost = preference + field.cost(_rect(center, size))
            if cost < best_cost:
                best, best_cost = center, cost
        result[label_id] = best
        field.placed.append(_rect(best, size))
    return result
