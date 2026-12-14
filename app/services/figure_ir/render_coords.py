"""Renderers for coordinate figures: Oxy (points, vectors, lines, circles, conics) and Oxyz."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

from app.services.figure_ir.check import split_points
from app.services.figure_ir.codec import fmt
from app.services.figure_ir.draw import Canvas, Fit, Point
from app.services.figure_ir.models import CoordPoint, OxyFigure, OxyzFigure, OxyzLine

Box = tuple[float, float, float, float]  # x_min, y_min, x_max, y_max (world)


def clip_polyline(points: Sequence[Point], box: Box) -> list[list[Point]]:
    """Pieces of a sampled curve inside a world box (points outside split the curve)."""
    x0, y0, x1, y1 = box
    pieces: list[list[Point]] = [[]]
    for x, y in points:
        if x0 <= x <= x1 and y0 <= y <= y1 and math.isfinite(x) and math.isfinite(y):
            pieces[-1].append((x, y))
        elif pieces[-1]:
            pieces.append([])
    return [piece for piece in pieces if len(piece) >= 2]


def clip_line(a: float, b: float, c: float, box: Box) -> tuple[Point, Point] | None:
    """The part of a·x + b·y + c = 0 inside the box."""
    x0, y0, x1, y1 = box
    found: list[Point] = []
    if abs(b) > 1e-12:
        for x in (x0, x1):
            y = -(a * x + c) / b
            if y0 - 1e-9 <= y <= y1 + 1e-9:
                found.append((x, y))
    if abs(a) > 1e-12:
        for y in (y0, y1):
            x = -(b * y + c) / a
            if x0 - 1e-9 <= x <= x1 + 1e-9:
                found.append((x, y))
    unique: list[Point] = []
    for p in found:
        if all(math.dist(p, q) > 1e-6 for q in unique):
            unique.append(p)
    if len(unique) < 2:
        return None
    unique.sort()
    return unique[0], unique[-1]


def _named(name: str) -> str:
    """A curve or surface name in parentheses, once: C → (C), (C) stays (C)."""
    name = name.strip()
    return name if name.startswith("(") and name.endswith(")") else f"({name})"


def _ticks(low: float, high: float) -> list[int]:
    span = high - low
    step = 1 if span <= 14 else 2 if span <= 28 else 5 if span <= 70 else 0
    if not step:
        return []
    return [
        v
        for v in range(math.ceil(low), math.floor(high) + 1)
        if v % step == 0 and v != 0
    ]


def draw_axes(
    canvas: Canvas,
    fit: Fit,
    box: Box,
    names: tuple[str, str] = ("x", "y"),
    ticks: bool = True,
) -> None:
    """Both axes with arrows, O, axis names and integer ticks."""
    x0, y0, x1, y1 = box
    origin = fit(0, 0)
    canvas.arrow_path(fit(x0, 0), fit(x1, 0), "axis_x")
    canvas.arrow_path(fit(0, y0), fit(0, y1), "axis_y")
    canvas.text(names[0], fit(x1, 0)[0] - 4, origin[1] + 16, "axis_name")
    canvas.text(names[1], origin[0] - 14, fit(0, y1)[1] + 6, "axis_name")
    canvas.text("O", origin[0] - 12, origin[1] + 14, "origin")
    if not ticks:
        return
    for v in _ticks(x0 + 0.5, x1 - 0.5):
        x, y = fit(v, 0)
        canvas.line((x, y - 3), (x, y + 3), name="tick")
        canvas.text(str(v), x, y + 15, "tick_x", beside=(x, y))
    for v in _ticks(y0 + 0.5, y1 - 0.5):
        x, y = fit(0, v)
        canvas.line((x - 3, y), (x + 3, y), name="tick")
        canvas.text(str(v), x - 14, y, "tick_y", beside=(x, y))


Coords = tuple[float, ...]


def built_from_others(coords: dict[str, Coords]) -> set[str]:
    """Points built from the others: the midpoint of two, or the centroid of three.

    Their coordinates are worked out in the solution ("D là trung điểm của BC"), not read
    off the figure; a guide would give them away and fill the figure with dashes.
    """
    from itertools import combinations

    found: set[str] = set()
    for name, here in coords.items():
        others = [c for other, c in coords.items() if other != name]
        for size in (2, 3):
            if any(
                all(
                    math.isclose(here[i], sum(c[i] for c in group) / size, abs_tol=1e-6)
                    for i in range(len(here))
                )
                for group in combinations(others, size)
            ):
                found.add(name)
                break
    return found


def drawn_pairs(
    segments: Sequence[str], polygons: Sequence[str], vectors: Sequence[str]
) -> set[frozenset[str]]:
    """Every pair of points joined on the figure (segment, polygon side or vector)."""
    pairs: set[frozenset[str]] = set()
    for item in [*segments, *vectors]:
        names = split_points(item)
        if len(names) == 2:
            pairs.add(frozenset(names))
    for polygon in polygons:
        names = split_points(polygon)
        if len(names) > 2:
            pairs |= {
                frozenset(pair)
                for pair in zip(names, [*names[1:], names[0]], strict=True)
            }
    return pairs


def mark_midpoints(
    canvas: Canvas, coords: dict[str, Coords], joined: set[frozenset[str]]
) -> None:
    """Equal marks on both halves of every drawn segment whose midpoint is a named point."""
    rank = 0
    for name, here in coords.items():
        for first, second in sorted(tuple(sorted(pair)) for pair in joined):
            if name in (first, second) or first not in coords or second not in coords:
                continue
            a, b = coords[first], coords[second]
            if all(
                math.isclose(here[i], (a[i] + b[i]) / 2, abs_tol=1e-6)
                for i in range(len(here))
            ):
                if all(n in canvas.points for n in (first, name, second)):
                    for end in (first, second):
                        canvas.equal_marks(
                            canvas.points[end],
                            canvas.points[name],
                            count=rank % 3 + 1,
                            name=f"equal_{name}".replace("'", "p"),
                        )
                    rank += 1
                break


def _label_side(point: CoordPoint, at: Point, middle: Point) -> Point:
    """What a point's name is written away from: a point on an axis keeps its name off the
    axis numbers (above the x-axis, right of the y-axis); any other faces away from the figure.
    """
    if abs(point.y) < 1e-9 and abs(point.x) > 1e-9:
        return (at[0], at[1] + 40)
    if abs(point.x) < 1e-9 and abs(point.y) > 1e-9:
        return (at[0] - 40, at[1])
    return middle


def _oxy_box(figure: OxyFigure) -> Box:
    xs = [p.x for p in figure.points]
    ys = [p.y for p in figure.points]
    for circle in figure.circles:
        xs += [circle.cx - circle.r, circle.cx + circle.r]
        ys += [circle.cy - circle.r, circle.cy + circle.r]
    for conic in figure.conics:
        if conic.kind == "ellipse":
            xs += [-(conic.a or 1), conic.a or 1]
            ys += [-(conic.b or 1), conic.b or 1]
        elif conic.kind == "hyperbola":
            xs += [-2.2 * (conic.a or 1), 2.2 * (conic.a or 1)]
            ys += [-2.0 * (conic.b or 1), 2.0 * (conic.b or 1)]
        else:
            p = conic.p or 1
            xs += [0, 4 * p]
            ys += [-2.9 * p, 2.9 * p]
    if figure.axes or not xs:
        xs.append(0.0)
        ys.append(0.0)
    if len(xs) == 1:
        xs += [-3, 3]
        ys += [-3, 3]
    pad = max(1.0, 0.12 * max(max(xs) - min(xs), max(ys) - min(ys)))
    return (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)


_MAX_GUIDED_POINTS = 6


def _readable(value: float) -> bool:
    """A coordinate a student reads off the ticks: a whole or a half unit."""
    return abs(value * 2 - round(value * 2)) < 1e-9


def _guides(figure: OxyFigure) -> list[tuple[CoordPoint, str]]:
    """Dashed guides from the points that sit on readable coordinates to both axes.

    Points the student reads off the axes get a guide to each axis; a point at an
    unreadable spot (a foot of an altitude at 121/26) gets none, and a point on an axis needs
    none (its guide would run along the axis). Lines and circles do not carry the reading of a
    point, so they keep the guides; a grid or a conic does without. With more than a few
    such points no guide is drawn, so the figure does not fill with dashes. A guide that runs
    along a longer one (same coordinate, same side of the axis) is left out.
    """
    if not figure.axes or figure.grid or figure.conics:
        return []
    readable = [p for p in figure.points if _readable(p.x) and _readable(p.y)]
    if not readable or len(readable) > _MAX_GUIDED_POINTS:
        return []
    found: list[tuple[CoordPoint, str]] = []
    seen: set[tuple[str, float, bool]] = set()
    for axis in ("x", "y"):
        # Farthest from the axis first: a shorter guide on the same line is then covered.
        along = sorted(readable, key=lambda p: -abs(p.y if axis == "x" else p.x))
        for point in along:
            position, distance = (
                (point.x, point.y) if axis == "x" else (point.y, point.x)
            )
            if abs(distance) < 1e-9 or abs(position) < 1e-9:
                continue  # the point is on that axis, or the guide would run along the other one
            key = (axis, round(position, 6), distance > 0)
            if key in seen:
                continue
            seen.add(key)
            found.append((point, axis))
    return found


def render_oxy(figure: OxyFigure) -> Canvas:
    """Draw an Oxy figure (or a vector diagram without axes)."""
    canvas = Canvas()
    box = _oxy_box(figure)
    fit = Fit([box[0], box[2]], [box[1], box[3]], (60, 40, 740, 560))
    if figure.axes:
        draw_axes(canvas, fit, box)
    if figure.grid and figure.axes:
        for v in range(math.ceil(box[0]), math.floor(box[2]) + 1):
            if v:
                canvas.line(fit(v, box[1]), fit(v, box[3]), "dashed", "grid")
        for v in range(math.ceil(box[1]), math.floor(box[3]) + 1):
            if v:
                canvas.line(fit(box[0], v), fit(box[2], v), "dashed", "grid")
    for line in figure.lines:
        clipped = clip_line(line.a, line.b, line.c, box)
        if clipped:
            canvas.line(fit(*clipped[0]), fit(*clipped[1]), name="line")
            x, y = fit(*clipped[1])
            canvas.text(line.name, x - 14, y + (14 if y < 300 else -14), "line_name")
    for circle in figure.circles:
        samples = [
            (
                circle.cx + circle.r * math.cos(t / 60 * 2 * math.pi),
                circle.cy + circle.r * math.sin(t / 60 * 2 * math.pi),
            )
            for t in range(61)
        ]
        canvas.path([fit(*p) for p in samples], name="circle")
        top = fit(circle.cx + circle.r * 0.72, circle.cy + circle.r * 0.72)
        canvas.text(_named(circle.name), top[0] + 18, top[1] - 10, "circle_name")
        if circle.center_name:
            canvas.point(
                circle.center_name,
                *fit(circle.cx, circle.cy),
                away=fit(circle.cx - 1, circle.cy - 1),
            )
    for conic in figure.conics:
        _draw_conic(canvas, fit, box, conic)
    middle = (
        fit(
            sum(p.x for p in figure.points) / len(figure.points),
            sum(p.y for p in figure.points) / len(figure.points),
        )
        if figure.points
        else fit(0, 0)
    )
    for point, axis in _guides(figure):
        at = fit(point.x, point.y)
        end = fit(point.x, 0) if axis == "x" else fit(0, point.y)
        canvas.line(at, end, "dashed", f"guide_{point.name}_{axis}")
    for point in figure.points:
        at = fit(point.x, point.y)
        canvas.point(
            point.name,
            *at,
            away=_label_side(point, at, middle) if figure.axes else middle,
        )
    for polygon in figure.polygons:
        names = split_points(polygon)
        for a, b in zip(names, [*names[1:], names[0]], strict=True):
            if a in canvas.points and b in canvas.points:
                canvas.line(canvas.points[a], canvas.points[b], name="polygon")
    for segment in figure.segments:
        names = split_points(segment)
        if len(names) == 2 and all(e in canvas.points for e in names):
            canvas.line(
                canvas.points[names[0]], canvas.points[names[1]], name="segment"
            )
    for vector in figure.vectors:
        names = split_points(vector)
        if len(names) == 2 and all(e in canvas.points for e in names):
            canvas.arrow(names[0], names[1])
    mark_midpoints(
        canvas,
        {p.name: (p.x, p.y) for p in figure.points},
        drawn_pairs(figure.segments, figure.polygons, figure.vectors),
    )
    canvas.drop_ticks_near_points()
    canvas.settle_labels()
    return canvas


def _draw_conic(canvas: Canvas, fit: Fit, box: Box, conic) -> None:
    if conic.kind == "ellipse":
        a, b = conic.a or 2.0, conic.b or 1.0
        pts = [
            (a * math.cos(t / 90 * 2 * math.pi), b * math.sin(t / 90 * 2 * math.pi))
            for t in range(91)
        ]
        canvas.path([fit(*p) for p in pts], name="conic")
        focal = math.sqrt(abs(a * a - b * b))
        foci = (
            [(-focal, 0.0), (focal, 0.0)] if a >= b else [(0.0, -focal), (0.0, focal)]
        )
        label = fit(a * 0.75, b * 0.75)
    elif conic.kind == "hyperbola":
        a, b = conic.a or 2.0, conic.b or 1.0
        for sign in (-1, 1):
            pts = [
                (sign * a * math.cosh(t / 30), b * math.sinh(t / 30))
                for t in range(-75, 76)
            ]
            for piece in clip_polyline(pts, box):
                canvas.path([fit(*p) for p in piece], name="conic")
        for slope in (b / a, -b / a):
            ends = clip_line(slope, -1.0, 0.0, box)
            if ends:
                canvas.line(fit(*ends[0]), fit(*ends[1]), "dashed", "asymptote")
        focal = math.sqrt(a * a + b * b)
        foci = [(-focal, 0.0), (focal, 0.0)]
        label = fit(a * 1.6, b * 1.25)
    else:
        p = conic.p or 1.0
        pts = [
            ((t / 20) ** 2 / (2 * p), t / 20)
            for t in range(-80 * int(max(p, 1)), 80 * int(max(p, 1)) + 1)
        ]
        for piece in clip_polyline(pts, box):
            canvas.path(
                [fit(*q) for q in piece[:: max(1, len(piece) // 200)]], name="conic"
            )
        foci = [(p / 2, 0.0)]
        label = fit(2 * p, 2 * p)
    canvas.text(_named(conic.name), label[0] + 22, label[1] - 6, "conic_name")
    if conic.foci:
        names = ["F"] if len(foci) == 1 else ["F1", "F2"]
        for name, focus in zip(names, foci, strict=True):
            canvas.point(name, *fit(*focus), away=fit(focus[0], focus[1] + 1))


# --- Oxyz -----------------------------------------------------------------------------------

View = tuple[float, float]  # foreshortening of Ox, its angle below Oy in degrees
_TEXTBOOK_VIEW: View = (0.55, 40.0)
# Ways to draw Ox, all close to the textbook one (shortened to about half, 30°–45° below Oy):
# a steeper or longer Ox no longer reads as the usual Oxyz picture. The figure gets the one
# that keeps every point clear of the other points, of O, of the axes and of the lines it does
# not lie on, and no two lines along each other: the textbook view alone can put a vertex on
# O or carry a side through O ("AC đi qua gốc tọa độ" on the page).
_VIEWS: tuple[View, ...] = tuple(
    (k, float(angle)) for k in (0.5, 0.55, 0.6) for angle in (30, 35, 40, 45)
)
_MAX_SPACE_GUIDES = 4


def project3(x: float, y: float, z: float, view: View = _TEXTBOOK_VIEW) -> Point:
    """Textbook Oxyz view: Oy to the right, Oz up, Ox towards the viewer (down-left)."""
    k, angle = view[0], math.radians(view[1])
    return (y - k * x * math.cos(angle), z - k * x * math.sin(angle))


def _plane_patch(
    plane, center: tuple[float, float, float], size: float
) -> list[tuple[float, float, float]]:
    normal = (plane.a, plane.b, plane.c)
    length = math.sqrt(sum(v * v for v in normal))
    n = tuple(v / length for v in normal)
    distance = (
        plane.a * center[0] + plane.b * center[1] + plane.c * center[2] + plane.d
    ) / length
    foot = tuple(center[i] - distance * n[i] for i in range(3))
    helper = (0.0, 0.0, 1.0) if abs(n[2]) < 0.9 else (1.0, 0.0, 0.0)
    u = (
        n[1] * helper[2] - n[2] * helper[1],
        n[2] * helper[0] - n[0] * helper[2],
        n[0] * helper[1] - n[1] * helper[0],
    )
    u_len = math.sqrt(sum(v * v for v in u))
    u = tuple(v / u_len for v in u)
    v = (
        n[1] * u[2] - n[2] * u[1],
        n[2] * u[0] - n[0] * u[2],
        n[0] * u[1] - n[1] * u[0],
    )
    return [
        tuple(foot[i] + size * (su * u[i] + sv * v[i]) for i in range(3))
        for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1))
    ]


Space = tuple[float, float, float]


def _space_guides(figure: OxyzFigure) -> list[tuple[str, Space, Space]]:
    """Dashed guides that show where the coordinates of a point are read, as textbooks draw them.

    For M(a; b; c): MM' down to M'(a; b; 0) in Oxy, then from M' to a on Ox and to b on Oy,
    and from M across to c on Oz. A point on a coordinate plane or an axis needs fewer, and a
    point at an unreadable spot (a centroid at 2/3) none, nor a point built from the others
    (a midpoint, a centroid). Planes and lines keep the guides (the textbook way to show where
    a point is). With more than a few such points, or with a sphere, no guide is drawn, so the
    figure does not fill with dashes: the points then carry their coordinates in their names
    (``_coordinate_captions``).
    """
    if figure.spheres:
        return []
    derived = built_from_others({p.name: (p.x, p.y, p.z) for p in figure.points})
    readable = [
        p
        for p in figure.points
        if p.name not in derived and all(_readable(v) for v in (p.x, p.y, p.z))
    ]
    readable = [p for p in readable if sum(abs(v) > 1e-9 for v in (p.x, p.y, p.z)) >= 2]
    if not readable or len(readable) > _MAX_SPACE_GUIDES:
        return []
    found: list[tuple[str, Space, Space]] = []
    for p in readable:
        a, b, c = p.x, p.y, p.z
        here = (a, b, c)
        if abs(c) < 1e-9:  # in Oxy
            found += [(p.name, here, (a, 0.0, 0.0)), (p.name, here, (0.0, b, 0.0))]
        elif abs(a) < 1e-9:  # in Oyz
            found += [(p.name, here, (0.0, b, 0.0)), (p.name, here, (0.0, 0.0, c))]
        elif abs(b) < 1e-9:  # in Oxz
            found += [(p.name, here, (a, 0.0, 0.0)), (p.name, here, (0.0, 0.0, c))]
        else:
            below = (a, b, 0.0)
            found += [
                (p.name, here, below),
                (p.name, below, (a, 0.0, 0.0)),
                (p.name, below, (0.0, b, 0.0)),
                (p.name, here, (0.0, 0.0, c)),
            ]
    unique: list[tuple[str, Space, Space]] = []
    for item in found:
        if all({item[1], item[2]} != {other[1], other[2]} for other in unique):
            unique.append(item)
    return unique


_MIN_TICK_GAP = 26.0


def _ticks_have_room(
    stops: Sequence[Space], at: Callable[[float, float, float], Point]
) -> bool:
    """The numbers the guides write on each axis are far enough apart to read on the page."""
    for axis in range(3):
        values = sorted(
            {
                round(stop[axis], 6)
                for stop in stops
                if abs(stop[axis]) > 1e-9
                and all(abs(stop[i]) < 1e-9 for i in range(3) if i != axis)
            }
        )
        marks = [
            at(*tuple(v if i == axis else 0.0 for i in range(3)))
            for v in [0.0, *values]
        ]
        marks.sort()
        if any(
            math.dist(a, b) < _MIN_TICK_GAP
            for a, b in zip(marks, marks[1:], strict=False)
        ):
            return False
    return True


def _coordinate_captions(figure: OxyzFigure, guided: bool) -> dict[str, str]:
    """ "A(2; 1; 1)" for the points a student reads but no guide shows: when they are too many
    for guides, or their numbers would crowd the axes, or with a sphere, the coordinates are
    written beside the names instead."""
    if guided:
        return {}
    derived = built_from_others({p.name: (p.x, p.y, p.z) for p in figure.points})
    return {
        p.name: f"{p.name}({fmt(p.x)}; {fmt(p.y)}; {fmt(p.z)})"
        for p in figure.points
        if p.name not in derived and all(_readable(v) for v in (p.x, p.y, p.z))
    }


def _space_distance(p: Space, a: Space, b: Space) -> float:
    d = tuple(b[i] - a[i] for i in range(3))
    length = sum(v * v for v in d)
    t = (
        0.0
        if length < 1e-12
        else max(0.0, min(1.0, sum((p[i] - a[i]) * d[i] for i in range(3)) / length))
    )
    return math.dist(p, tuple(a[i] + t * d[i] for i in range(3)))


def _flat_distance(p: Point, a: Point, b: Point) -> float:
    vx, vy = b[0] - a[0], b[1] - a[1]
    length = vx * vx + vy * vy
    t = (
        0.0
        if length < 1e-12
        else max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / length))
    )
    return math.dist(p, (a[0] + t * vx, a[1] + t * vy))


def _segments_gap(a: Point, b: Point, c: Point, d: Point) -> float:
    def turn(p: Point, q: Point, r: Point) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    if turn(a, b, c) * turn(a, b, d) < 0 and turn(c, d, a) * turn(c, d, b) < 0:
        return 0.0
    return min(
        _flat_distance(a, c, d),
        _flat_distance(b, c, d),
        _flat_distance(c, a, b),
        _flat_distance(d, a, b),
    )


def _on_line(p: Space, a: Space, b: Space, size: float) -> bool:
    d = tuple(b[i] - a[i] for i in range(3))
    w = tuple(p[i] - a[i] for i in range(3))
    cross = (
        d[1] * w[2] - d[2] * w[1],
        d[2] * w[0] - d[0] * w[2],
        d[0] * w[1] - d[1] * w[0],
    )
    return math.sqrt(sum(v * v for v in cross)) < 1e-6 * size * max(
        math.sqrt(sum(v * v for v in d)), 1e-12
    )


def _clearance(
    points: dict[str, Space], strokes: list[tuple[Space, Space]], view: View
) -> float:
    """How clearly a view separates things: no two points meet on the page, no point sits on
    a line it is not on in space, and no two lines run along each other on the page."""
    flat = {name: project3(*p, view=view) for name, p in points.items()}
    ends = [project3(*q, view=view) for stroke in strokes for q in stroke]
    every = [*flat.values(), *ends]
    if len(every) < 2:
        return 1.0
    xs, ys = [q[0] for q in every], [q[1] for q in every]
    diagonal = math.hypot(max(xs) - min(xs), max(ys) - min(ys)) or 1.0
    size = max(math.dist(a, b) for a in points.values() for b in points.values()) or 1.0
    names = list(points)
    apart = min(
        (
            math.dist(flat[a], flat[b]) / diagonal
            for i, a in enumerate(names)
            for b in names[i + 1 :]
            if math.dist(points[a], points[b]) > 1e-6 * size
        ),
        default=1.0,
    )
    clear = 1.0
    for name, here in points.items():
        for a, b in strokes:
            if _space_distance(here, a, b) < 1e-6 * size:
                continue  # the point is on that line in space
            clear = min(
                clear,
                _flat_distance(
                    flat[name], project3(*a, view=view), project3(*b, view=view)
                )
                / diagonal,
            )
    sharpest = math.pi / 2
    page = [(project3(*a, view=view), project3(*b, view=view)) for a, b in strokes]
    for i, (a, b) in enumerate(strokes):
        for j in range(i + 1, len(strokes)):
            c, d = strokes[j]
            if _on_line(c, a, b, size) and _on_line(d, a, b, size):
                continue  # one line in space
            (pa, pb), (pc, pd) = page[i], page[j]
            if _segments_gap(pa, pb, pc, pd) > 0.02 * diagonal:
                continue
            u, v = (pb[0] - pa[0], pb[1] - pa[1]), (pd[0] - pc[0], pd[1] - pc[1])
            nu, nv = math.hypot(*u), math.hypot(*v)
            if nu < 1e-9 or nv < 1e-9:
                continue
            cosine = abs(u[0] * v[0] + u[1] * v[1]) / (nu * nv)
            sharpest = min(sharpest, math.acos(min(1.0, cosine)))
    return (
        min(1.0, apart / 0.06)
        + min(1.0, clear / 0.03)
        + min(1.0, sharpest / math.radians(10))
    )


def _choose_view(points: dict[str, Space], strokes: list[tuple[Space, Space]]) -> View:
    """The view that reads best; the farther from the textbook view, the more it must gain."""
    best, best_score = _TEXTBOOK_VIEW, _clearance(points, strokes, _TEXTBOOK_VIEW)
    for view in _VIEWS:
        drift = (
            abs(view[0] - _TEXTBOOK_VIEW[0]) / 0.05
            + abs(view[1] - _TEXTBOOK_VIEW[1]) / 5
        )
        score = _clearance(points, strokes, view) - 0.04 * drift
        if score > best_score + 1e-9:
            best, best_score = view, score
    return best


def _clip_space_line(
    line: OxyzLine, lows: Space, highs: Space
) -> tuple[Space, Space] | None:
    """The part of a line inside the box where the figure lies (None when it misses the box)."""
    start, direction = (line.x0, line.y0, line.z0), (line.u, line.v, line.w)
    t0, t1 = -math.inf, math.inf
    for i in range(3):
        if abs(direction[i]) < 1e-12:
            if not lows[i] - 1e-9 <= start[i] <= highs[i] + 1e-9:
                return None
            continue
        ta, tb = (lows[i] - start[i]) / direction[i], (highs[i] - start[i]) / direction[
            i
        ]
        t0, t1 = max(t0, min(ta, tb)), min(t1, max(ta, tb))
    if not t1 - t0 > 1e-9:
        return None
    near: Space = (
        start[0] + t0 * direction[0],
        start[1] + t0 * direction[1],
        start[2] + t0 * direction[2],
    )
    far: Space = (
        start[0] + t1 * direction[0],
        start[1] + t1 * direction[1],
        start[2] + t1 * direction[2],
    )
    return near, far


def _inside(p: Point, triangle: Sequence[Point]) -> bool:
    def turn(a: Point, b: Point) -> float:
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])

    signs = [turn(triangle[i], triangle[(i + 1) % 3]) for i in range(3)]
    return all(v >= 0 for v in signs) or all(v <= 0 for v in signs)


_PLANE_LABEL_SPOTS = (
    (1 / 3, 1 / 3, 1 / 3),
    (0.6, 0.2, 0.2),
    (0.2, 0.6, 0.2),
    (0.2, 0.2, 0.6),
    (0.45, 0.45, 0.1),
    (0.45, 0.1, 0.45),
    (0.1, 0.45, 0.45),
)


def _plane_label_spot(
    own: Sequence[Point],
    others: Sequence[Sequence[Point]],
    strokes: Sequence[tuple[Point, Point]],
) -> Point:
    """A spot inside a plane's drawn triangle that no other plane covers, away from lines:
    two planes cutting the same axis are drawn as nested triangles, and a name at the
    centre of the larger one lands inside the smaller."""
    best, best_score = own[0], -math.inf
    for weights in _PLANE_LABEL_SPOTS:
        spot = (
            sum(w * q[0] for w, q in zip(weights, own, strict=True)),
            sum(w * q[1] for w, q in zip(weights, own, strict=True)),
        )
        covered = sum(_inside(spot, other) for other in others if len(other) == 3)
        room = min((_flat_distance(spot, a, b) for a, b in strokes), default=50.0)
        score = (
            min(room, 40.0)
            - 100.0 * covered
            - (0.0 if weights[0] == weights[1] else 2.0)
        )
        if score > best_score:
            best, best_score = spot, score
    return best


def render_oxyz(figure: OxyzFigure) -> Canvas:
    """Draw an Oxyz figure: axes, points, vectors, spheres, planes and lines."""
    canvas = Canvas()
    coords = [(p.x, p.y, p.z) for p in figure.points]
    coords += [
        (s.cx + dx * s.r, s.cy + dy * s.r, s.cz + dz * s.r)
        for s in figure.spheres
        for dx, dy, dz in (
            (1, 0, 0),
            (-1, 0, 0),
            (0, 1, 0),
            (0, -1, 0),
            (0, 0, 1),
            (0, 0, -1),
        )
    ]
    intercepts: list[list[Space]] = []
    for plane in figure.planes:
        hits: list[Space] = []
        for axis in range(3):
            coefficient = (plane.a, plane.b, plane.c)[axis]
            if abs(coefficient) > 1e-12 and abs(plane.d) > 1e-12:
                value = -plane.d / coefficient
                hits.append(
                    (
                        value if axis == 0 else 0.0,
                        value if axis == 1 else 0.0,
                        value if axis == 2 else 0.0,
                    )
                )
        intercepts.append(hits if len(hits) == 3 else [])
        coords += hits if len(hits) == 3 else []
    span = max([abs(v) for c in coords for v in c] + [3.0])
    # Lines are drawn across the box the rest of the figure fills, a little past it.
    lows = tuple(min([c[i] for c in coords] + [0.0]) - 0.12 * span for i in range(3))
    highs = tuple(max([c[i] for c in coords] + [0.0]) + 0.12 * span for i in range(3))
    line_ends: list[tuple[Space, Space]] = []
    for line in figure.lines:
        clipped = _clip_space_line(line, lows, highs)  # type: ignore[arg-type]
        if clipped is None:
            length = math.sqrt(line.u**2 + line.v**2 + line.w**2)
            t = span * 0.9 / length
            clipped = (
                (line.x0 - t * line.u, line.y0 - t * line.v, line.z0 - t * line.w),
                (line.x0 + t * line.u, line.y0 + t * line.v, line.z0 + t * line.w),
            )
        line_ends.append(clipped)
    # Each axis reaches a little past the farthest thing drawn along it (and past the others'
    # share, so a short axis is still an axis), and runs back through O only when something
    # sits on its negative side.
    ends: list[tuple[float, float]] = []
    for axis in range(3):
        high = max([c[axis] for c in coords] + [0.0])
        low = min([c[axis] for c in coords] + [0.0])
        ends.append(
            (
                low - 0.22 * span if low < -1e-9 else 0.0,
                max(high, 0.45 * span) + 0.3 * span,
            )
        )
    axis_points = [
        tuple(ends[i][k] if j == i else 0.0 for j in range(3))
        for i in range(3)
        for k in range(2)
    ]

    # The view: every named point and O kept clear of each other and of the lines drawn.
    named: dict[str, Space] = {p.name: (p.x, p.y, p.z) for p in figure.points}
    named.setdefault("O", (0.0, 0.0, 0.0))
    strokes3: list[tuple[Space, Space]] = []
    if figure.axes:
        for i in range(3):
            strokes3.append(tuple(tuple(ends[i][k] if j == i else 0.0 for j in range(3)) for k in range(2)))  # type: ignore[arg-type]
    for pair in drawn_pairs(figure.segments, figure.polygons, figure.vectors):
        a_name, b_name = sorted(pair)
        if a_name in named and b_name in named:
            strokes3.append((named[a_name], named[b_name]))
    for hits in intercepts:
        strokes3 += [(hits[i], hits[(i + 1) % 3]) for i in range(len(hits))]
    strokes3 += line_ends
    view = _choose_view(named, strokes3)

    flat = [
        project3(c[0], c[1], c[2], view=view)
        for c in coords + axis_points + [q for pair in line_ends for q in pair]
    ]
    fit = Fit([x for x, _ in flat], [y for _, y in flat], (80, 45, 720, 555))

    def at(x: float, y: float, z: float) -> Point:
        return fit(*project3(x, y, z, view=view))

    origin = at(0, 0, 0)
    guides = _space_guides(figure) if figure.axes else []
    if guides and not _ticks_have_room([stop for _, _, stop in guides], at):
        guides = []
    if figure.axes:
        for axis, name in enumerate("xyz"):
            start = [0.0, 0.0, 0.0]
            start[axis] = ends[axis][0]
            end = [0.0, 0.0, 0.0]
            end[axis] = ends[axis][1]
            canvas.arrow_path(at(*start), at(*end), f"axis_{name}")
            tip = at(*end)
            direction = (tip[0] - origin[0], tip[1] - origin[1])
            length = math.hypot(*direction) or 1.0
            # The name sits just past the arrowhead, a little to its side (x below, y above, z right).
            side = {"x": (8.0, 6.0), "y": (2.0, -12.0), "z": (12.0, 4.0)}[name]
            canvas.text(
                name,
                tip[0] + 10 * direction[0] / length + side[0],
                tip[1] + 10 * direction[1] / length + side[1],
                "axis_name",
            )
        canvas.text("O", origin[0] - 13, origin[1] + 4, "origin")
    middle = (
        at(*(sum(c[i] for c in coords) / len(coords) for i in range(3)))
        if coords
        else origin
    )
    for sphere in figure.spheres:
        cx, cy = at(sphere.cx, sphere.cy, sphere.cz)
        radius = math.dist(
            at(sphere.cx, sphere.cy, sphere.cz),
            at(sphere.cx, sphere.cy + sphere.r, sphere.cz),
        )
        canvas.path(
            [
                (
                    cx + radius * math.cos(t / 72 * 2 * math.pi),
                    cy + radius * math.sin(t / 72 * 2 * math.pi),
                )
                for t in range(73)
            ],
            name="sphere",
        )
        canvas.path(
            [
                (
                    cx + radius * math.cos(t / 36 * math.pi),
                    cy + 0.3 * radius * math.sin(t / 36 * math.pi),
                )
                for t in range(37)
            ],
            name="equator",
        )
        canvas.path(
            [
                (
                    cx + radius * math.cos(t / 36 * math.pi + math.pi),
                    cy + 0.3 * radius * math.sin(t / 36 * math.pi + math.pi),
                )
                for t in range(37)
            ],
            "dashed",
            "equator",
        )
        canvas.line((cx, cy), (cx + radius, cy), "dashed", "radius")
        canvas.point(sphere.center_name, cx, cy, away=(cx + 6, cy + 10))
        canvas.text(
            _named(sphere.name),
            cx + 0.75 * radius + 16,
            cy - 0.75 * radius - 6,
            "sphere_name",
        )
    centre = (
        (
            sum(c[0] for c in coords) / len(coords),
            sum(c[1] for c in coords) / len(coords),
            sum(c[2] for c in coords) / len(coords),
        )
        if coords
        else (0.0, 0.0, 0.0)
    )
    outlines = [
        [at(*corner) for corner in (hits or _plane_patch(plane, centre, span * 0.8))]
        for plane, hits in zip(figure.planes, intercepts, strict=True)
    ]
    page_strokes = [(at(*a), at(*b)) for a, b in strokes3]
    for index, (plane, screen) in enumerate(zip(figure.planes, outlines, strict=True)):
        for a, b in zip(screen, [*screen[1:], screen[0]], strict=True):
            canvas.line(a, b, name="plane")
        others = [outline for other, outline in enumerate(outlines) if other != index]
        if len(screen) == 3:
            cx, cy = _plane_label_spot(screen, others, page_strokes)
            canvas.text(_named(plane.name), cx, cy, "plane_name")
        else:
            cx = sum(p[0] for p in screen) / len(screen)
            cy = sum(p[1] for p in screen) / len(screen)
            canvas.text(_named(plane.name), cx + 10, cy + 4, "plane_name")
    for line, (first, last) in zip(figure.lines, line_ends, strict=True):
        a, b = at(*first), at(*last)
        canvas.line(a, b, name="line3")
        canvas.text(line.name, b[0] + 12, b[1] - 8, "line_name")
    if figure.axes:
        marked: set[tuple[int, float]] = set()

        def tick(stop: Space) -> None:
            """A short tick across the axis and the coordinate beside it, away from the figure."""
            for axis in range(3):
                value = stop[axis]
                if abs(value) < 1e-9 or any(
                    abs(stop[i]) > 1e-9 for i in range(3) if i != axis
                ):
                    continue  # the end is not on an axis
                if (axis, round(value, 6)) in marked:
                    continue
                marked.add((axis, round(value, 6)))
                x, y = at(*stop)
                across = {0: (5.0, 0.0), 1: (0.0, 5.0), 2: (5.0, 0.0)}[axis]
                canvas.line(
                    (x - across[0], y - across[1]),
                    (x + across[0], y + across[1]),
                    name="tick",
                )
                offset = {0: (-12.0, 8.0), 1: (0.0, 16.0), 2: (-16.0, 0.0)}[axis]
                canvas.text(
                    fmt(value),
                    x + offset[0],
                    y + offset[1],
                    "tick_value",
                    beside=(x, y),
                )

        for name, guide_start, guide_stop in guides:
            canvas.line(at(*guide_start), at(*guide_stop), "dashed", f"guide_{name}")
            tick(guide_stop)
        # Where a plane cuts the axes is how its equation is read off the figure.
        for hits in intercepts:
            for hit in hits:
                if all(_readable(v) for v in hit):
                    tick(hit)
    captions = _coordinate_captions(figure, bool(guides))
    for point in figure.points:
        canvas.point(
            point.name,
            *at(point.x, point.y, point.z),
            away=middle,
            caption=captions.get(point.name),
        )
    for group, draw in ((figure.segments, "segment"), (figure.polygons, "polygon")):
        for item in group:
            names = split_points(item)
            pairs = list(zip(names, names[1:], strict=False)) + (
                [(names[-1], names[0])] if draw == "polygon" and len(names) > 2 else []
            )
            for a_name, b_name in pairs:
                if a_name in canvas.points and b_name in canvas.points:
                    canvas.line(canvas.points[a_name], canvas.points[b_name], name=draw)
    for vector in figure.vectors:
        names = split_points(vector)
        if len(names) == 2 and all(e in canvas.points for e in names):
            canvas.arrow(names[0], names[1])
    mark_midpoints(
        canvas,
        {p.name: (p.x, p.y, p.z) for p in figure.points},
        drawn_pairs(figure.segments, figure.polygons, figure.vectors),
    )
    canvas.drop_ticks_near_points()
    canvas.settle_labels()
    return canvas
