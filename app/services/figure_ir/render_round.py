"""One renderer for every object built from round solids on a vertical axis.

A stack (top to bottom) of cylinders, cones, frustums, half spheres and standing rings, with
strips or rings wrapped around a wall, is drawn from its profile: each solid's silhouette,
then each horizontal circle where two solids meet, solid where it can be seen from slightly
above and dashed where it is hidden. Given lengths are written on the figure, to scale.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.services.figure_ir.codec import fmt
from app.services.figure_ir.draw import Canvas, ellipse
from app.services.figure_ir.models import RoundBody, RoundFigure, RoundSegment

TILT = 0.3  # ellipse height / width of a horizontal circle


@dataclass
class _Slab:
    """A segment placed on the axis (world units, y downward from the body's top)."""

    segment: RoundSegment
    top: float
    bottom: float
    r_top: float  # radius of the silhouette at the top (0 at an apex)
    r_bottom: float
    inner: float = 0.0  # inner radius of a standing ring


@dataclass
class _Layout:
    slabs: list[_Slab]
    height: float
    width: float  # largest radius, collars included
    collars: list[tuple[_Slab, str, float, float, float]] = field(default_factory=list)


def _radius_hint(body: RoundBody) -> float:
    known = [s.r for s in body.segments if s.r] + [
        s.r2 for s in body.segments if s.r2 and s.kind != "ring"
    ]
    return max(known) if known else 3.0


def _layout(body: RoundBody) -> _Layout:
    hint = _radius_hint(body)
    slabs: list[_Slab] = []
    y = 0.0
    previous_bottom: float | None = None
    for index, segment in enumerate(body.segments):
        following = body.segments[index + 1] if index + 1 < len(body.segments) else None
        neighbour = (
            previous_bottom
            or (
                following.r
                if following and following.r and following.kind != "ring"
                else None
            )
            or hint
        )
        kind = segment.kind
        if kind == "sphere":
            r = segment.r or hint
            slabs.append(_Slab(segment, y, y + 2 * r, r, r))
            y += 2 * r
            previous_bottom = None
            continue
        if kind == "hemisphere":
            r = segment.r or neighbour
            if segment.apex == "up":
                slabs.append(_Slab(segment, y, y + r, 0.0, r))
                previous_bottom = r
            else:
                slabs.append(_Slab(segment, y, y + r, r, 0.0))
                previous_bottom = None
            y += r
            continue
        if kind == "ring":
            outer = segment.r or neighbour * 1.3
            inner = segment.r2 or min(neighbour, outer * 0.8)
            h = segment.h or 0.35 * outer
            slabs.append(_Slab(segment, y, y + h, outer, outer, inner))
            y += h
            previous_bottom = outer
            continue
        if kind == "cone":
            r = segment.r or neighbour
            h = segment.h or (
                math.sqrt(segment.l**2 - r**2)
                if segment.l and segment.l > r
                else 1.4 * r
            )
            top_r, bottom_r = (0.0, r) if segment.apex == "up" else (r, 0.0)
            slabs.append(_Slab(segment, y, y + h, top_r, bottom_r))
            y += h
            previous_bottom = bottom_r or None
            continue
        if kind == "frustum":
            top_r = segment.r or neighbour
            bottom_r = segment.r2 or top_r * 1.6
            h = segment.h or max(top_r, bottom_r)
            slabs.append(_Slab(segment, y, y + h, top_r, bottom_r))
            y += h
            previous_bottom = bottom_r
            continue
        r = segment.r or neighbour  # cylinder
        h = segment.h or 1.6 * r
        slabs.append(_Slab(segment, y, y + h, r, r))
        y += h
        previous_bottom = r
    layout = _Layout(slabs, y, max(max(s.r_top, s.r_bottom) for s in slabs))
    for collar in body.collars:
        if collar.on >= len(slabs):
            continue
        slab = slabs[collar.on]
        height = slab.bottom - slab.top
        r_wall = max(slab.r_top, slab.r_bottom)
        if collar.kind == "band":
            h = collar.h or 0.25 * height
            start = collar.from_top if collar.from_top is not None else (height - h) / 2
            outer = r_wall * 1.03
        else:
            h = collar.h or 0.35 * height
            start = (
                collar.from_top
                if collar.from_top is not None
                else (height - h if collar.at_foot else 0.0)
            )
            outer = collar.r_out or r_wall * 1.3
        start = min(max(start, 0.0), max(height - h, 0.0))
        layout.collars.append(
            (slab, collar.kind, slab.top + start, slab.top + start + h, outer)
        )
        layout.width = max(layout.width, outer)
    return layout


class _Body:
    """Draws one laid-out body at a canvas position."""

    def __init__(  # noqa: PLR0913 - one call site, named arguments
        self,
        canvas: Canvas,
        layout: _Layout,
        body: RoundBody,
        *,
        cx: float,
        top: float,
        scale: float,
        unit: str,
        names: dict[str, str],
        hidden: bool = False,
    ) -> None:
        self.c, self.l, self.cx, self.top, self.s = canvas, layout, cx, top, scale
        self.unit, self.names, self.hidden = unit, names, hidden
        self.sources = list(body.collars)
        self.radius_rows: list[tuple[float, float]] = []

    def y(self, world: float) -> float:
        return self.top + world * self.s

    def style(self, visible: str) -> str:
        return "dashed" if self.hidden else visible

    def ring(self, y: float, r: float, front: str, back: str, name: str) -> None:
        rx, ry = r * self.s, r * self.s * TILT
        if rx < 0.5:
            return
        self.c.path(ellipse(self.cx, y, rx, ry, 0, math.pi), self.style(front), name)
        self.c.path(
            ellipse(self.cx, y, rx, ry, math.pi, 2 * math.pi), self.style(back), name
        )

    def draw(self) -> None:
        slabs, s = self.l.slabs, self.s
        hidden_walls = [
            (y1, y2) for slab, kind, y1, y2, _ in self.l.collars if kind == "ring"
        ]
        for index, slab in enumerate(slabs):
            kind = slab.segment.kind
            top, bottom = self.y(slab.top), self.y(slab.bottom)
            if kind == "sphere":
                r = slab.r_top * s
                center = (top + bottom) / 2
                self.c.path(
                    ellipse(self.cx, center, r, r, 0, 2 * math.pi, 72),
                    self.style("solid"),
                    "sphere",
                )
                self.ring(center, slab.r_top, "solid", "dashed", "equator")
                continue
            if kind == "hemisphere":
                r = max(slab.r_top, slab.r_bottom) * s
                if slab.segment.apex == "up":
                    self.c.path(
                        ellipse(self.cx, bottom, r, r, math.pi, 2 * math.pi),
                        self.style("solid"),
                        "dome",
                    )
                else:
                    self.c.path(
                        ellipse(self.cx, top, r, r, 0, math.pi),
                        self.style("solid"),
                        "bowl",
                    )
                continue
            for side in (-1, 1):
                start = (self.cx + side * slab.r_top * s, top)
                end = (self.cx + side * slab.r_bottom * s, bottom)
                self._wall(start, end, slab, hidden_walls, f"side{index}")
        self._boundaries()
        for slab, collar_kind, y1, y2, outer in self.l.collars:
            self._collar(slab, collar_kind, y1, y2, outer)
        self.c.line(
            (self.cx, self.y(0)), (self.cx, self.y(self.l.height)), "dashed", "axis"
        )

    def _wall(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        slab: _Slab,
        hidden: list[tuple[float, float]],
        name: str,
    ) -> None:
        """A side line, dashed where a ring wrapped around the wall hides it."""
        cuts = sorted(
            (max(self.y(y1), start[1]), min(self.y(y2), end[1]))
            for y1, y2 in hidden
            if self.y(y2) > start[1]
            and self.y(y1) < end[1]
            and slab.r_top == slab.r_bottom
        )
        y, x = start[1], start[0]
        for low, high in cuts:
            if low > y:
                self.c.line((x, y), (x, low), self.style("solid"), name)
            self.c.line((x, low), (x, high), "dashed", name)
            y = high
        if end[1] > y:
            self.c.line((x if cuts else start[0], y), end, self.style("solid"), name)

    def _boundaries(self) -> None:
        slabs = [slab for slab in self.l.slabs if slab.segment.kind != "sphere"]
        if not slabs:
            return
        first, last = slabs[0], slabs[-1]
        if first.r_top > 0:
            self.ring(self.y(first.top), first.r_top, "solid", "solid", "top")
            if first.segment.kind == "ring":
                self.ring(self.y(first.top), first.inner, "solid", "solid", "ring_hole")
        for upper, lower in zip(slabs, slabs[1:], strict=False):
            y = self.y(upper.bottom)
            above, below = upper.r_bottom, lower.r_top
            if above <= 0 and below <= 0:
                continue
            if math.isclose(above, below, rel_tol=1e-6):
                self.ring(y, above, "solid", "dashed", "joint")
            elif above > below:
                self.ring(y, above, "solid", "dashed", "joint")
                if below > 0:
                    self.ring(y, below, "dashed", "dashed", "joint_hidden")
            else:
                self.ring(y, below, "solid", "solid", "ledge")
                if above > 0:
                    self.ring(y, above, "solid", "dashed", "joint")
        if last.r_bottom > 0:
            self.ring(self.y(last.bottom), last.r_bottom, "solid", "dashed", "bottom")

    def _collar(
        self, slab: _Slab, kind: str, y1: float, y2: float, outer: float
    ) -> None:
        top, bottom, s = self.y(y1), self.y(y2), self.s
        if kind == "band":
            self.ring(top, outer, "solid", "dashed", "band")
            self.ring(bottom, outer, "solid", "dashed", "band")
        else:
            self.ring(top, outer, "solid", "solid", "collar_top")
            self.ring(top, slab.r_top, "solid", "dashed", "collar_inner")
            self.ring(bottom, outer, "solid", "dashed", "collar_bottom")
        for side in (-1, 1):
            self.c.line(
                (self.cx + side * outer * s, top),
                (self.cx + side * outer * s, bottom),
                self.style("solid"),
                "collar_side",
            )

    # --- names and lengths ---------------------------------------------------------------

    def annotate(self, segments_given: bool = True) -> None:
        s, c, unit = self.s, self.c, self.unit
        slabs = self.l.slabs
        flats = [
            (self.y(slab.bottom), slab.r_bottom)
            for slab in slabs
            if slab.r_bottom > 0 and slab.segment.kind != "sphere"
        ]
        if slabs[0].r_top > 0 and slabs[0].segment.kind != "sphere":
            flats.insert(0, (self.y(slabs[0].top), slabs[0].r_top))
        apexes = [
            self.y(slab.top) if slab.r_top == 0 else self.y(slab.bottom)
            for slab in slabs
            if slab.segment.kind == "cone"
        ]
        spheres = [slab for slab in slabs if slab.segment.kind == "sphere"]
        center_name, rim_name = self.names["center"], self.names["rim"]
        if spheres:
            slab = spheres[0]
            y = (self.y(slab.top) + self.y(slab.bottom)) / 2
            r = slab.r_top * s
            c.line((self.cx, y), (self.cx + r, y), "dashed", "radius")
            c.point(center_name, self.cx, y, away=(self.cx + 10, y - 10))
            c.point(rim_name, self.cx + r, y, away=(self.cx, y))
            self.radius_rows.append((y, slab.r_top))
            if slab.segment.r:
                c.text(
                    f"{fmt(slab.segment.r)} {unit}", self.cx + r / 2, y - 12, "dim_r"
                )
        elif flats:
            y, r = flats[-1]
            c.line((self.cx, y), (self.cx + r * s, y), "dashed", "radius")
            c.point(center_name, self.cx, y, away=(self.cx - 8, y - 14))
            c.point(rim_name, self.cx + r * s, y, away=(self.cx + r * s - 6, y - 14))
            self.radius_rows.append((y, r))
            if len(flats) > 1 and self.names.get("top_center"):
                top_y = flats[0][0]
                if abs(top_y - y) > 20:
                    c.point(
                        self.names["top_center"],
                        self.cx,
                        top_y,
                        away=(self.cx - 8, top_y + 14),
                    )
        for index, y in enumerate(apexes[:2]):
            name = self.names["apex"] + ("'" if index else "")
            # The name goes outside the body: below a bottom apex, above a top one.
            c.point(
                name,
                self.cx,
                y,
                away=(self.cx, y + (-1 if y > self.y(self.l.height / 2) else 1) * 10),
            )
        if segments_given:
            self._lengths()

    def _lengths(self) -> None:
        s, c, unit = self.s, self.c, self.unit
        labelled: set[float] = set()
        right_edge = self.cx + self.l.width * s + 14
        for slab in self.l.slabs:
            segment = slab.segment
            top, bottom = self.y(slab.top), self.y(slab.bottom)
            # Radii: on a dashed radius at a flat face, once per face and value.
            faces: list[tuple[float, float | None, float]] = []
            if segment.kind == "ring":
                faces = [(top, segment.r, slab.r_top), (top, segment.r2, slab.inner)]
            elif segment.kind == "frustum":
                faces = [
                    (top, segment.r, slab.r_top),
                    (bottom, segment.r2, slab.r_bottom),
                ]
            elif segment.kind in ("cylinder", "hemisphere", "cone"):
                face_y = bottom if slab.r_bottom > 0 else top
                faces = [(face_y, segment.r, max(slab.r_top, slab.r_bottom))]
            for position, (face_y, value, radius) in enumerate(faces):
                if not value:
                    continue
                # One label per radius of the body (a cone on a cylinder shares its radius).
                key = round(value, 6)
                if key in labelled:
                    continue
                labelled.add(key)
                if not any(
                    abs(face_y - y) < 2 and math.isclose(r, radius)
                    for y, r in self.radius_rows
                ):
                    c.line(
                        (self.cx, face_y),
                        (self.cx + radius * s, face_y),
                        "dashed",
                        "radius",
                    )
                    self.radius_rows.append((face_y, radius))
                # Two radii on one face (a ring's outer and inner): one above, one below the line.
                # Under the line above the named bottom radius (point names such as O' sit above).
                below = (segment.kind == "ring" and position == 1) or (
                    segment.kind != "ring" and face_y < self.radius_rows[0][0] - 1
                )
                c.text(
                    f"{fmt(value)} {unit}",
                    self.cx + radius * s * (0.5 if below else 0.72),
                    face_y + (12 if below else -11),
                    "dim_r",
                )
            if segment.h and segment.kind not in ("sphere", "hemisphere"):
                if segment.kind == "cone":
                    c.text(
                        f"{fmt(segment.h)} {unit}",
                        self.cx + 24,
                        (top + bottom) / 2,
                        "dim_h",
                    )
                else:
                    c.text(
                        f"{fmt(segment.h)} {unit}",
                        right_edge + 18,
                        top + (bottom - top) * 0.3,
                        "dim_h",
                    )
            if segment.l and segment.kind in ("cone", "frustum"):
                x1 = self.cx + slab.r_top * s
                x2 = self.cx + slab.r_bottom * s
                c.text(
                    f"{fmt(segment.l)} {unit}",
                    (x1 + x2) / 2 + 28,
                    (top + bottom) / 2,
                    "dim_l",
                )
        left_edge = self.cx - self.l.width * s - 30
        for (slab, _kind, y1, y2, _outer), source in zip(
            self.l.collars, self.sources, strict=False
        ):
            if source.h:
                c.line(
                    (left_edge + 18, self.y(y1)),
                    (left_edge + 18, self.y(y2)),
                    "dashed",
                    "guide",
                )
                c.text(
                    f"{fmt(source.h)} {unit}",
                    left_edge - 8,
                    (self.y(y1) + self.y(y2)) / 2,
                    "dim_band",
                )
            if source.from_top:
                c.line(
                    (left_edge + 18, self.y(slab.top)),
                    (left_edge + 18, self.y(y1)),
                    "dashed",
                    "guide",
                )
                c.text(
                    f"{fmt(source.from_top)} {unit}",
                    left_edge - 8,
                    (self.y(slab.top) + self.y(y1)) / 2,
                    "dim_gap",
                )
            if source.r_out:
                c.text(
                    f"{fmt(source.r_out)} {unit}",
                    right_edge + 10,
                    self.y(y1) - 4,
                    "dim_ring",
                )


_BODY_NAMES = (
    {"center": "O", "rim": "A", "top_center": "O'", "apex": "S"},
    {"center": "I", "rim": "B", "top_center": "I'", "apex": "T"},
)


def render_round(figure: RoundFigure) -> Canvas:
    """Draw a round-solid figure."""
    canvas = Canvas()
    layouts = [_layout(body) for body in figure.bodies]
    tilt_pad = [layout.width * TILT for layout in layouts]
    if figure.arrangement == "side_by_side" and len(layouts) == 2:
        gap = 0.8 * max(layout.width for layout in layouts)
        world_w = 2 * layouts[0].width + 2 * layouts[1].width + gap
        world_h = max(
            layout.height + 2 * pad
            for layout, pad in zip(layouts, tilt_pad, strict=True)
        )
        scale = min(560 / world_w, 440 / world_h)
        left = 400 - world_w * scale / 2
        centers = (
            left + layouts[0].width * scale,
            left + (2 * layouts[0].width + gap + layouts[1].width) * scale,
        )
        tops = [300 - (layout.height * scale) / 2 for layout in layouts]
    else:
        main = layouts[0]
        world_h = main.height + 2 * tilt_pad[0]
        scale = min(500 / (2 * main.width), 430 / world_h)
        centers = (400.0, 400.0)
        tops = [300 - main.height * scale / 2]
        if len(layouts) == 2:
            inner = layouts[1]
            only_sphere = (
                len(inner.slabs) == 1 and inner.slabs[0].segment.kind == "sphere"
            )
            inner_top = (
                tops[0]
                + (
                    (main.height - inner.height) / 2
                    if only_sphere
                    else (main.height - inner.height)
                )
                * scale
            )
            tops.append(inner_top)
    bodies = []
    for index, (layout, body) in enumerate(zip(layouts, figure.bodies, strict=True)):
        drawer = _Body(
            canvas,
            layout,
            body,
            cx=centers[index],
            top=tops[index],
            scale=scale,
            unit=figure.unit,
            names=_BODY_NAMES[index],
            hidden=figure.arrangement == "inside" and index == 1,
        )
        drawer.draw()
        bodies.append(drawer)
    for drawer in bodies:
        drawer.annotate()
    if figure.arrangement == "side_by_side" and figure.arrow and len(bodies) == 2:
        x1 = centers[0] + layouts[0].width * scale + 18
        x2 = centers[1] - layouts[1].width * scale - 18
        if x2 - x1 > 30:
            canvas.arrow_path((x1, 300), (x2, 300))
    return canvas
