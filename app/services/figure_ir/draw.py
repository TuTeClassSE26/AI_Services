"""Drawing helpers shared by the figure renderers (800 × 600 canvas, y downward)."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

from app.schemas.stem_visual import (
    LabelElement,
    PointElement,
    PolylineElement,
    SegmentElement,
    TypedSpecElement,
)
from app.services.figure_ir.labels import Anchor, settle

WIDTH, HEIGHT = 800.0, 600.0
LEFT, RIGHT, TOP, BOTTOM = 50.0, 750.0, 45.0, 560.0
Point = tuple[float, float]


def point_id(name: str) -> str:
    """Element id of a named point: A → p_A, A' → p_Ap, A1 → p_A1."""
    return "p_" + name.replace("'", "p")


class Canvas:
    """Collects spec elements with unique ids."""

    def __init__(self) -> None:
        self.elements: list[TypedSpecElement] = []
        self.points: dict[str, Point] = {}
        self.anchors: dict[str, Anchor] = {}
        self._used: set[str] = set()

    def _unique(self, base: str) -> str:
        candidate, index = base, 1
        while candidate in self._used:
            index += 1
            candidate = f"{base}_{index}"
        self._used.add(candidate)
        return candidate

    def path(
        self, points: Sequence[Point], style: str = "solid", name: str = "curve"
    ) -> None:
        """A polyline (at least two distinct points, clamped to the canvas)."""
        clean = [
            (round(_clamp(x, 2, WIDTH - 2), 2), round(_clamp(y, 2, HEIGHT - 2), 2))
            for x, y in points
        ]
        deduped = [p for i, p in enumerate(clean) if i == 0 or p != clean[i - 1]]
        if len(deduped) < 2 or _length(deduped) < 0.5:
            return
        for start in range(0, len(deduped), 255):
            chunk = deduped[max(0, start - 1) : start + 255]
            if len(chunk) >= 2:
                self.elements.append(
                    PolylineElement(
                        id=self._unique(f"curve_{name}"),
                        points=tuple(chunk),
                        style="dashed" if style == "dashed" else "solid",
                        bindings=(name,),
                    )
                )

    def line(
        self, p: Point, q: Point, style: str = "solid", name: str = "line"
    ) -> None:
        """A straight segment."""
        self.path((p, q), style, name)

    def text(
        self,
        text: str,
        x: float,
        y: float,
        name: str = "lbl",
        fixed: bool = False,
        beside: Point | None = None,
    ) -> None:
        """A free label (``fixed``: it keeps its place when labels are settled).

        ``beside``: the label belongs next to that spot (a number beside its tick) and is
        settled like a point's name, preferring the side of (x, y), so it never sits on a line.
        """
        label_id = self._unique(f"lbl_{name}")
        x, y = round(_clamp(x, 14, WIDTH - 14), 2), round(_clamp(y, 12, HEIGHT - 10), 2)
        if beside is not None:
            self.anchors[label_id] = Anchor(
                "point", beside, prefer=(x - beside[0], y - beside[1])
            )
        else:
            self.anchors[label_id] = Anchor("fixed" if fixed else "free", (x, y))
        self.elements.append(LabelElement(id=label_id, text=text, x=x, y=y))

    def edge_text(
        self, text: str, p: Point, q: Point, away: Point, name: str = "dim"
    ) -> None:
        """A length written beside the middle of the segment pq, on the side away from ``away``."""
        mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
        label_id = self._unique(f"lbl_{name}")
        self.anchors[label_id] = Anchor("edge", p, q, (mx - away[0], my - away[1]))
        dx, dy = mx - away[0], my - away[1]
        norm = math.hypot(dx, dy) or 1.0
        self.elements.append(
            LabelElement(
                id=label_id,
                text=text,
                x=round(_clamp(mx + 20 * dx / norm, 14, WIDTH - 14), 2),
                y=round(_clamp(my + 16 * dy / norm, 12, HEIGHT - 10), 2),
            )
        )

    def point(
        self,
        name: str,
        x: float,
        y: float,
        away: Point | None = None,
        dot: bool = True,
        caption: str | None = None,
    ) -> None:
        """A named point; its name (or ``caption``, e.g. "A(2; 1; 1)") is written on the side
        facing away from ``away``."""
        if name in self.points:
            return
        x, y = round(_clamp(x, 6, WIDTH - 6), 2), round(_clamp(y, 6, HEIGHT - 6), 2)
        self.points[name] = (x, y)
        self.elements.append(
            PointElement(
                id=point_id(name), x=x, y=y, label=None, visible=dot, bindings=(name,)
            )
        )
        dx, dy = (x - away[0], y - away[1]) if away else (1.0, -1.0)
        norm = math.hypot(dx, dy) or 1.0
        label_id = self._unique(f"pt_{point_id(name)[2:]}")
        self.anchors[label_id] = Anchor("point", (x, y), prefer=(dx, dy))
        self.elements.append(
            LabelElement(
                id=label_id,
                text=caption or name,
                x=round(_clamp(x + 16 * dx / norm, 10, WIDTH - 10), 2),
                y=round(_clamp(y + 15 * dy / norm, 10, HEIGHT - 8), 2),
                bindings=(name,),
            )
        )

    def drop_ticks_near_points(self, distance: float = 14.0) -> None:
        """Remove axis numbers written where a named point (or its name) sits."""
        spots = [
            (e.x, e.y)
            for e in self.elements
            if isinstance(e, LabelElement) and e.id.startswith("pt_")
        ]
        spots += list(self.points.values())
        self.elements = [
            e
            for e in self.elements
            if not (
                isinstance(e, LabelElement)
                and e.id.startswith(("lbl_tick", "lbl_origin"))
                and any(math.dist((e.x, e.y), spot) < distance for spot in spots)
            )
        ]

    def settle_labels(self) -> None:
        """Move every label to the free spot nearest where it belongs (see ``labels.settle``)."""
        strokes: list[tuple[Point, Point]] = []
        dots: list[Point] = []
        positions = {
            e.id: (e.x, e.y) for e in self.elements if isinstance(e, PointElement)
        }
        for element in self.elements:
            if isinstance(element, PolylineElement):
                strokes += list(zip(element.points, element.points[1:], strict=False))
            elif isinstance(element, SegmentElement):
                ends = positions.get(element.from_point), positions.get(
                    element.to_point
                )
                if ends[0] and ends[1]:
                    strokes.append((ends[0], ends[1]))
            elif isinstance(element, PointElement) and element.visible:
                dots.append((element.x, element.y))
        labels = [
            (e.id, e.text, self.anchors.get(e.id, Anchor("fixed", (e.x, e.y))))
            for e in self.elements
            if isinstance(e, LabelElement)
        ]
        placed = settle(labels, strokes, dots)
        self.elements = [
            (
                e.model_copy(
                    update={
                        "x": round(_clamp(placed[e.id][0], 10, WIDTH - 10), 2),
                        "y": round(_clamp(placed[e.id][1], 10, HEIGHT - 8), 2),
                    }
                )
                if isinstance(e, LabelElement) and e.id in placed
                else e
            )
            for e in self.elements
        ]

    def arrow(self, start: str, end: str, name: str = "vec") -> None:
        """A vector between two named points."""
        self.elements.append(
            SegmentElement(
                id=self._unique(f"s_{name}"),
                from_point=point_id(start),
                to_point=point_id(end),
                arrow_end=True,
                bindings=(f"{start}{end}",),
            )
        )

    def right_angle(
        self,
        at: Point,
        first: Point,
        second: Point,
        size: float = 11.0,
        name: str = "right",
    ) -> None:
        """A right-angle mark at ``at`` between the directions to ``first`` and ``second``.

        The mark follows the drawn arms, so in an oblique view it is the projected square.
        """
        arms = []
        for target in (first, second):
            dx, dy = target[0] - at[0], target[1] - at[1]
            length = math.hypot(dx, dy)
            if length < 1e-6:
                return
            arms.append((dx / length * size, dy / length * size))
        (ux, uy), (vx, vy) = arms
        self.path(
            [
                (at[0] + ux, at[1] + uy),
                (at[0] + ux + vx, at[1] + uy + vy),
                (at[0] + vx, at[1] + vy),
            ],
            name=name,
        )

    def equal_marks(
        self,
        p: Point,
        q: Point,
        count: int = 1,
        size: float = 6.0,
        gap: float = 4.0,
        name: str = "equal",
    ) -> None:
        """Short strokes across the middle of pq: segments with the same number of strokes are equal."""
        dx, dy = q[0] - p[0], q[1] - p[1]
        length = math.hypot(dx, dy)
        if length < 4 * size or count < 1:
            return
        ux, uy = dx / length, dy / length
        # Slanted a little off the perpendicular, as textbooks draw them.
        nx, ny = -uy + 0.35 * ux, ux + 0.35 * uy
        norm = math.hypot(nx, ny)
        nx, ny = nx / norm * size, ny / norm * size
        mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
        for index in range(count):
            offset = (index - (count - 1) / 2) * gap
            cx, cy = mx + ux * offset, my + uy * offset
            self.line((cx - nx, cy - ny), (cx + nx, cy + ny), name=name)

    def arrow_path(self, p: Point, q: Point, name: str = "arrow") -> None:
        """A free arrow (shaft and head) between two canvas positions."""
        self.line(p, q, name=name)
        angle = math.atan2(q[1] - p[1], q[0] - p[0])
        for turn in (2.6, -2.6):
            self.line(
                q,
                (
                    q[0] + 12 * math.cos(angle + turn),
                    q[1] + 12 * math.sin(angle + turn),
                ),
                name=name,
            )

    def hatch(
        self, outline: Sequence[Point], spacing: float = 9.0, name: str = "hatch"
    ) -> None:
        """Diagonal hatching inside a polygon (how textbooks shade a region)."""
        if len(outline) < 3:
            return
        lows = [x - y for x, y in outline]
        start, stop = min(lows), max(lows)
        c = start + spacing / 2
        while c < stop:
            # Line x - y = c: intersect with each polygon edge.
            crossings: list[Point] = []
            for (x1, y1), (x2, y2) in zip(
                outline, [*outline[1:], outline[0]], strict=True
            ):
                f1, f2 = x1 - y1 - c, x2 - y2 - c
                if (f1 <= 0 < f2) or (f2 <= 0 < f1):
                    t = f1 / (f1 - f2)
                    crossings.append((x1 + t * (x2 - x1), y1 + t * (y2 - y1)))
            crossings.sort()
            for first, second in zip(crossings[::2], crossings[1::2], strict=False):
                if math.dist(first, second) > 2:
                    self.line(first, second, name=name)
            c += spacing


def ellipse(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    start: float = 0.0,
    stop: float = 2 * math.pi,
    steps: int = 48,
) -> list[Point]:
    """Points of an ellipse arc (angles measured with y downward: 0..π is the front half)."""
    return [
        (
            cx + rx * math.cos(start + (stop - start) * i / steps),
            cy + ry * math.sin(start + (stop - start) * i / steps),
        )
        for i in range(steps + 1)
    ]


class Fit:
    """Maps world coordinates (y up) into the canvas box, keeping proportions."""

    def __init__(
        self,
        xs: Iterable[float],
        ys: Iterable[float],
        box: tuple[float, float, float, float] = (LEFT, TOP, RIGHT, BOTTOM),
    ) -> None:
        xs, ys = list(xs), list(ys)
        self.x0, self.x1 = min(xs), max(xs)
        self.y0, self.y1 = min(ys), max(ys)
        left, top, right, bottom = box
        span_x = max(self.x1 - self.x0, 1e-9)
        span_y = max(self.y1 - self.y0, 1e-9)
        self.scale = min((right - left) / span_x, (bottom - top) / span_y)
        self.ox = left + ((right - left) - span_x * self.scale) / 2
        self.oy = top + ((bottom - top) - span_y * self.scale) / 2

    def __call__(self, x: float, y: float) -> Point:
        """__call__."""
        return (
            self.ox + (x - self.x0) * self.scale,
            self.oy + (self.y1 - y) * self.scale,
        )


def _clamp(value: float, low: float, high: float) -> float:
    return min(max(value, low), high)


def _length(points: Sequence[Point]) -> float:
    return sum(math.dist(a, b) for a, b in zip(points, points[1:], strict=False))
