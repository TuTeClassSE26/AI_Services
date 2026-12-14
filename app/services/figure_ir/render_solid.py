"""One renderer for pyramids, prisms, boxes and tetrahedra with auxiliary points.

The solid is built in 3D from its base shape and given lengths, projected the way Vietnamese
textbooks draw space figures (oblique view, depth to the upper right), and every edge is
dashed exactly when no face that can be seen holds it. Auxiliary points (midpoints, feet of
perpendiculars, centroids, intersections) are computed in 3D, so a segment to them is
dashed when it runs inside the solid.
"""

from __future__ import annotations

import math

from app.services.figure_ir.check import split_points
from app.services.figure_ir.codec import fmt
from app.services.figure_ir.draw import Canvas, Fit
from app.services.figure_ir.models import SolidFigure

Vec = tuple[float, float, float]
_K, _ANGLE = 0.55, math.radians(38)
_VIEW: Vec = (_K * math.cos(_ANGLE), -1.0, _K * math.sin(_ANGLE))  # towards the viewer


def _sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a: Vec, b: Vec) -> Vec:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _mul(a: Vec, k: float) -> Vec:
    return (a[0] * k, a[1] * k, a[2] * k)


def _dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec, b: Vec) -> Vec:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _mean(points: list[Vec]) -> Vec:
    n = len(points)
    return (
        sum(p[0] for p in points) / n,
        sum(p[1] for p in points) / n,
        sum(p[2] for p in points) / n,
    )


def _norm(a: Vec) -> float:
    return math.sqrt(_dot(a, a))


def project(p: Vec) -> tuple[float, float]:
    """Oblique projection: x right, depth y to the upper right, z up (world units)."""
    return (p[0] + _K * p[1] * math.cos(_ANGLE), p[2] + _K * p[1] * math.sin(_ANGLE))


class _Lengths:
    def __init__(self, figure: SolidFigure) -> None:
        self.values = {
            frozenset(split_points(item.edge)): item.value for item in figure.lengths
        }

    def get(self, a: str, b: str) -> float | None:
        return self.values.get(frozenset((a, b)))

    def first(self, pairs: list[tuple[str, str]]) -> float | None:
        return next((v for a, b in pairs if (v := self.get(a, b)) is not None), None)


def _triangle(figure: SolidFigure, lengths: _Lengths) -> list[tuple[float, float]]:
    a_name, b_name, c_name = figure.base_vertices[:3]
    ab, bc, ca = (
        lengths.get(a_name, b_name),
        lengths.get(b_name, c_name),
        lengths.get(c_name, a_name),
    )
    if figure.base == "equilateral_triangle":
        side = ab or bc or ca or 4.0
        return [(0, 0), (side, 0), (side / 2, side * math.sqrt(3) / 2)]
    if ab and bc and ca and ab + bc > ca and bc + ca > ab and ca + ab > bc:
        x = (ab**2 + ca**2 - bc**2) / (2 * ab)
        return [(0, 0), (ab, 0), (x, math.sqrt(max(ca**2 - x**2, 1e-9)))]
    names = figure.base_vertices[:3]
    corner = figure.right_at if figure.right_at in names else names[0]
    index = names.index(corner)
    others = [names[(index + 1) % 3], names[(index + 2) % 3]]
    if figure.base == "right_triangle":
        p = lengths.get(corner, others[0]) or 4.0
        q = lengths.get(corner, others[1]) or 3.0
        local = {corner: (0.0, 0.0), others[0]: (p, 0.0), others[1]: (0.0, q)}
        return [local[name] for name in names]
    if figure.base == "isosceles_triangle":
        leg = lengths.get(corner, others[0]) or lengths.get(corner, others[1]) or 5.0
        base = lengths.get(others[0], others[1]) or 6.0
        height = math.sqrt(max(leg**2 - (base / 2) ** 2, 1.0))
        local = {
            others[0]: (0.0, 0.0),
            others[1]: (base, 0.0),
            corner: (base / 2, height),
        }
        return [local[name] for name in names]
    return [(0, 0), (ab or 5.0, 0), (1.6, 3.4)]


# The angle at A of a rhombus or parallelogram base the question gives no angle for, in
# order of preference. Leaning 60° in depth, the drawn base leans twice (the solid's own
# slant, then the oblique view) and a diagonal can stand upright, on top of the apex's
# height; the base is then drawn with the first lean that keeps every line apart.
_LEANS = (60.0, 70.0, 75.0, 80.0, 50.0, 45.0)


def _quad(
    figure: SolidFigure, lengths: _Lengths, lean: float = _LEANS[0]
) -> list[tuple[float, float]]:
    a, b, c, d = figure.base_vertices[:4]
    first = lengths.first([(a, b), (c, d)])
    second = lengths.first([(b, c), (a, d)])
    if figure.base == "square":
        diagonal = lengths.first([(a, c), (b, d)])
        side = first or second or (diagonal / math.sqrt(2) if diagonal else 4.0)
        return [(0, 0), (side, 0), (side, side), (0, side)]
    if figure.base == "rectangle":
        w, h = first or 6.0, second or 4.0
        return [(0, 0), (w, 0), (w, h), (0, h)]
    if figure.base in ("rhombus", "parallelogram"):
        w = first or 5.0
        h = (second or w) if figure.base == "parallelogram" else w
        angle = math.radians(lean)
        shift = (h * math.cos(angle), h * math.sin(angle))
        return [(0, 0), (w, 0), (w + shift[0], shift[1]), shift]
    bottom = first or 6.0  # trapezoid: AB the long base, CD the short one
    top = lengths.get(c, d) or bottom / 2
    depth = second or 3.0
    offset = (bottom - top) / 2
    return [(0, 0), (bottom, 0), (offset + top, depth), (offset, depth)]


def _circumcenter(p: list[Vec]) -> Vec:
    (ax, ay, _), (bx, by, _), (cx, cy, _) = p[:3]
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9:
        return _mean(p)
    ux = (
        (ax**2 + ay**2) * (by - cy)
        + (bx**2 + by**2) * (cy - ay)
        + (cx**2 + cy**2) * (ay - by)
    ) / d
    uy = (
        (ax**2 + ay**2) * (cx - bx)
        + (bx**2 + by**2) * (ax - cx)
        + (cx**2 + cy**2) * (bx - ax)
    ) / d
    return (ux, uy, 0.0)


def _foot_on_line(p: Vec, a: Vec, b: Vec) -> Vec:
    direction = _sub(b, a)
    t = _dot(_sub(p, a), direction) / max(_dot(direction, direction), 1e-12)
    return _add(a, _mul(direction, t))


def _foot_on_plane(p: Vec, a: Vec, b: Vec, c: Vec) -> Vec:
    normal = _cross(_sub(b, a), _sub(c, a))
    length = _dot(normal, normal)
    if length < 1e-12:
        return p
    return _sub(p, _mul(normal, _dot(_sub(p, a), normal) / length))


def _intersection(a: Vec, b: Vec, c: Vec, d: Vec) -> Vec:
    """Closest point between lines AB and CD (their intersection when they meet)."""
    u, v, w = _sub(b, a), _sub(d, c), _sub(a, c)
    uu, uv, vv, uw, vw = _dot(u, u), _dot(u, v), _dot(v, v), _dot(u, w), _dot(v, w)
    denominator = uu * vv - uv * uv
    if abs(denominator) < 1e-12:
        return _mean([a, b, c, d])
    s = (uv * vw - vv * uw) / denominator
    t = (uu * vw - uv * uw) / denominator
    return _mean([_add(a, _mul(u, s)), _add(c, _mul(v, t))])


def build_solid(
    figure: SolidFigure, lean: float = _LEANS[0]
) -> tuple[dict[str, Vec], list[list[str]]]:
    """3D positions of every named point and the faces (vertex names) of the solid.

    ``lean``: the angle at the first vertex of a rhombus or parallelogram base.
    """
    lengths = _Lengths(figure)
    quad = len(figure.base_vertices) == 4
    flat = _quad(figure, lengths, lean) if quad else _triangle(figure, lengths)
    names = figure.base_vertices
    base = [(x, y, 0.0) for x, y in flat]
    size = max(
        max(x for x, _ in flat) - min(x for x, _ in flat),
        max(y for _, y in flat) - min(y for _, y in flat),
    )
    points: dict[str, Vec] = dict(zip(names, base, strict=True))
    faces: list[list[str]] = [list(names)]
    center = _mean(base) if quad else _circumcenter(base)
    if figure.base == "equilateral_triangle":
        center = _mean(base)
    if figure.kind in ("pyramid", "tetrahedron"):
        apex = figure.apex or ("S" if figure.kind == "pyramid" else "D")
        if figure.apex_over == "vertex" and figure.apex_ref in points:
            foot = points[figure.apex_ref]
        elif (
            figure.apex_over == "midpoint"
            and len(split_points(figure.apex_ref or "")) == 2
        ):
            first, second = split_points(figure.apex_ref or "")
            foot = (
                _mean([points[first], points[second]])
                if first in points and second in points
                else center
            )
        elif figure.apex_over == "centroid":
            foot = _mean(base)
        else:
            foot = center
        height = figure.height
        if height is None and figure.apex_over == "vertex" and figure.apex_ref:
            height = lengths.get(apex, figure.apex_ref)
        if height is None:
            lateral = next(
                (lengths.get(apex, name) for name in names if lengths.get(apex, name)),
                None,
            )
            reach = max(_norm(_sub(points[n], foot)) for n in names)
            if lateral and lateral > reach and figure.apex_over != "vertex":
                height = math.sqrt(lateral**2 - reach**2)
        height = height or 1.15 * size
        points[apex] = (foot[0], foot[1], height)
        if figure.foot and figure.foot not in points:
            points[figure.foot] = foot
        faces += [
            [apex, names[i], names[(i + 1) % len(names)]] for i in range(len(names))
        ]
    else:
        tops = figure.top_vertices
        vertical = lengths.first(
            [(names[i], tops[i]) for i in range(min(len(names), len(tops)))]
        )
        height = (
            figure.height or vertical or (size if figure.kind == "cube" else 1.1 * size)
        )
        shift = (0.25 * size, 0.15 * size, 0.0) if figure.oblique else (0.0, 0.0, 0.0)
        for name, top in zip(names, tops, strict=False):
            p = points[name]
            points[top] = (p[0] + shift[0], p[1] + shift[1], height)
        faces.append(list(tops))
        faces += [
            [names[i], names[(i + 1) % len(names)], tops[(i + 1) % len(names)], tops[i]]
            for i in range(len(names))
        ]
        if figure.foot and figure.foot not in points:
            points[figure.foot] = center
    for point in figure.points:
        refs = [points[name] for name in point.of if name in points]
        if point.kind == "midpoint" and len(refs) == 2:
            points[point.name] = _mean(refs)
        elif point.kind == "on_segment" and len(refs) == 2:
            points[point.name] = _add(
                refs[0], _mul(_sub(refs[1], refs[0]), point.ratio or 0.5)
            )
        elif point.kind == "centroid" and len(refs) == 3:
            points[point.name] = _mean(refs)
        elif point.kind == "center":
            points[point.name] = center
        elif point.kind == "foot" and len(refs) == 3:
            points[point.name] = _foot_on_line(*refs)
        elif point.kind == "foot" and len(refs) == 4:
            points[point.name] = _foot_on_plane(*refs)
        elif point.kind == "intersection" and len(refs) == 4:
            points[point.name] = _intersection(*refs)
    return points, faces


def _visible_faces(points: dict[str, Vec], faces: list[list[str]]) -> list[bool]:
    inside = _mean([points[n] for face in faces for n in face])
    visible: list[bool] = []
    for face in faces:
        a, b, c = (points[n] for n in face[:3])
        normal = _cross(_sub(b, a), _sub(c, a))
        if _dot(normal, _sub(a, inside)) < 0:
            normal = _mul(normal, -1)
        visible.append(_dot(normal, _VIEW) > 1e-9)
    return visible


def _on_face(p: Vec, face: list[Vec]) -> bool:
    normal = _cross(_sub(face[1], face[0]), _sub(face[2], face[0]))
    length = _norm(normal)
    if length < 1e-12:
        return False
    if abs(_dot(_sub(p, face[0]), normal)) / length > 1e-6:
        return False
    # Inside the convex face: same side of every edge.
    signs = []
    for start, end in zip(face, [*face[1:], face[0]], strict=True):
        signs.append(_dot(_cross(_sub(end, start), _sub(p, start)), normal))
    return all(s >= -1e-6 for s in signs) or all(s <= 1e-6 for s in signs)


def _right_angles(
    figure: SolidFigure, points: dict[str, Vec]
) -> list[tuple[str, str, str]]:
    """Right angles the description states: an edge perpendicular to the base, a right
    corner of the base, and the foot of a perpendicular on a line."""
    marks: list[tuple[str, str, str]] = []
    base = figure.base_vertices
    if figure.apex and figure.apex_over == "vertex" and figure.apex_ref in base:
        index = base.index(figure.apex_ref)
        for neighbour in (base[index - 1], base[(index + 1) % len(base)]):
            marks.append((figure.apex_ref, figure.apex, neighbour))
    if figure.right_at in base and figure.base == "right_triangle":
        others = [name for name in base if name != figure.right_at]
        marks.append((figure.right_at, others[0], others[1]))
    for point in figure.points:
        if point.kind == "foot" and len(point.of) == 3 and point.name in points:
            source, end = point.of[0], next(
                (
                    n
                    for n in point.of[1:]
                    if math.dist(points[n], points[point.name]) > 1e-6
                ),
                None,
            )
            if end and math.dist(points[source], points[point.name]) > 1e-6:
                marks.append((point.name, source, end))
    return [
        mark for mark in dict.fromkeys(marks) if all(name in points for name in mark)
    ]


def _drawn_pairs(
    figure: SolidFigure, points: dict[str, Vec], faces: list[list[str]]
) -> tuple[list[frozenset[str]], list[tuple[str, str]]]:
    """Edges of the solid and the extra segments (heights, given segments, sections)."""
    edges: list[frozenset[str]] = []
    for face in faces:
        for start, end in zip(face, [*face[1:], face[0]], strict=True):
            key = frozenset((start, end))
            if key not in edges:
                edges.append(key)
    extra: list[tuple[str, str]] = []
    if figure.kind in ("pyramid", "tetrahedron") and figure.foot and figure.apex:
        extra.append((figure.apex, figure.foot))
    extra += [tuple(split_points(s)) for s in figure.segments if len(split_points(s)) == 2]  # type: ignore[misc]
    for section in figure.sections:
        extra += [
            (section[i], section[(i + 1) % len(section)]) for i in range(len(section))
        ]
    extra = [
        (a, b)
        for a, b in extra
        if a in points and b in points and frozenset((a, b)) not in edges
    ]
    return edges, extra


def _drawn_midpoints(
    figure: SolidFigure, points: dict[str, Vec], drawn: set[frozenset[str]]
) -> list[tuple[str, str, str]]:
    """(X, M, Y) for each midpoint M of a drawn segment XY, in the order the figure names them.

    The two halves XM and MY get equal marks: without them a midpoint the stem leaves to the
    figure ("trung điểm như trên hình") reads as any point of the segment.
    """
    found: list[tuple[str, str, str]] = []
    for point in figure.points:
        if point.kind != "midpoint" or len(point.of) != 2 or point.name not in points:
            continue
        first, second = point.of
        if first in points and second in points and frozenset((first, second)) in drawn:
            found.append((first, point.name, second))
    return found


def _segment_distance3(p: Vec, a: Vec, b: Vec) -> float:
    direction = _sub(b, a)
    length = _dot(direction, direction)
    t = (
        0.0
        if length < 1e-12
        else max(0.0, min(1.0, _dot(_sub(p, a), direction) / length))
    )
    return _norm(_sub(p, _add(a, _mul(direction, t))))


def _hull(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Convex hull (monotone chain), corners only."""
    ordered = sorted(set(points))
    if len(ordered) < 3:
        return ordered

    def turn(
        o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]
    ) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for q in ordered:
        while len(lower) >= 2 and turn(lower[-2], lower[-1], q) <= 1e-9:
            lower.pop()
        lower.append(q)
    upper: list[tuple[float, float]] = []
    for q in reversed(ordered):
        while len(upper) >= 2 and turn(upper[-2], upper[-1], q) <= 1e-9:
            upper.pop()
        upper.append(q)
    return lower[:-1] + upper[:-1]


def _spread(
    points: dict[str, Vec],
    pairs: list[tuple[str, str]],
    turn: float,
    corners: list[str] | None = None,
) -> float:
    """How readable the projection is once the solid is turned by ``turn`` about the vertical.

    Rewards points far apart, points far from lines they do not lie on, lines meeting at a
    point with a clear angle between them (no two edges drawn on top of each other), and the
    corners of the solid on its outline (none hidden behind a face, as textbooks draw them).
    """
    base = [p for p in points.values() if abs(p[2]) < 1e-9] or list(points.values())
    cx, cy = sum(p[0] for p in base) / len(base), sum(p[1] for p in base) / len(base)
    c, s = math.cos(turn), math.sin(turn)
    flat = {
        name: project(
            (
                cx + (p[0] - cx) * c - (p[1] - cy) * s,
                cy + (p[0] - cx) * s + (p[1] - cy) * c,
                p[2],
            )
        )
        for name, p in points.items()
    }
    xs, ys = [q[0] for q in flat.values()], [q[1] for q in flat.values()]
    diagonal = math.hypot(max(xs) - min(xs), max(ys) - min(ys)) or 1.0
    size = (
        max(_norm(_sub(a, b)) for a in points.values() for b in points.values()) or 1.0
    )
    names = list(points)
    apart = min(
        (
            math.dist(flat[a], flat[b]) / diagonal
            for i, a in enumerate(names)
            for b in names[i + 1 :]
            if _norm(_sub(points[a], points[b])) > 1e-6 * size
        ),
        default=1.0,
    )
    clear = 1.0
    for name in names:
        for a, b in pairs:
            if (
                name in (a, b)
                or _segment_distance3(points[name], points[a], points[b]) < 1e-6 * size
            ):
                continue
            (ax, ay), (bx, by), (px, py) = flat[a], flat[b], flat[name]
            vx, vy = bx - ax, by - ay
            length = vx * vx + vy * vy
            t = (
                0.0
                if length < 1e-12
                else max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / length))
            )
            clear = min(
                clear, math.dist((px, py), (ax + t * vx, ay + t * vy)) / diagonal
            )
    sharpest = math.pi
    for name in names:
        ends = [b if a == name else a for a, b in pairs if name in (a, b)]
        for i, first in enumerate(ends):
            for second in ends[i + 1 :]:
                u3, v3 = _sub(points[first], points[name]), _sub(
                    points[second], points[name]
                )
                if _norm(_cross(u3, v3)) < 1e-6 * _norm(u3) * _norm(v3):
                    continue  # the two lines are one line in space
                u = (flat[first][0] - flat[name][0], flat[first][1] - flat[name][1])
                v = (flat[second][0] - flat[name][0], flat[second][1] - flat[name][1])
                nu, nv = math.hypot(*u), math.hypot(*v)
                if nu < 1e-9 or nv < 1e-9:
                    continue
                cosine = max(-1.0, min(1.0, (u[0] * v[0] + u[1] * v[1]) / (nu * nv)))
                sharpest = min(sharpest, math.acos(cosine))
    outline = 1.0
    if corners:
        hull = _hull([flat[n] for n in corners if n in flat])
        outline = sum(
            any(math.dist(flat[n], q) < 1e-6 * diagonal for q in hull)
            for n in corners
            if n in flat
        ) / len(corners)
    return (
        min(1.0, apart / 0.12)
        + min(1.0, clear / 0.045)
        + min(1.0, sharpest / math.radians(16))
        + 1.5 * outline
        - 0.004 * abs(math.degrees(turn))
    )


def _turn_for_view(
    figure: SolidFigure, points: dict[str, Vec], faces: list[list[str]]
) -> dict[str, Vec]:
    """Turn a solid on a triangular base so no edge or point hides behind another.

    Boxes and solids on a four-sided base keep the textbook pose (AB in front, depth to the
    upper right); a triangle base is turned about the vertical by the angle that reads best.
    """
    if len(figure.base_vertices) != 3:
        return points
    edges, extra = _drawn_pairs(figure, points, faces)
    pairs = [tuple(sorted(key)) for key in edges] + extra
    corners = [
        *figure.base_vertices,
        *figure.top_vertices,
        *([figure.apex] if figure.apex else []),
    ]
    turns = [math.radians(d) for d in range(-180, 180, 15)]
    best = max(turns, key=lambda turn: _spread(points, pairs, turn, corners))  # type: ignore[arg-type]
    if abs(best) < 1e-9:
        return points
    base = [points[n] for n in figure.base_vertices]
    cx, cy = sum(p[0] for p in base) / 3, sum(p[1] for p in base) / 3
    c, s = math.cos(best), math.sin(best)
    return {
        name: (
            cx + (p[0] - cx) * c - (p[1] - cy) * s,
            cy + (p[0] - cx) * s + (p[1] - cy) * c,
            p[2],
        )
        for name, p in points.items()
    }


def _build_for_view(figure: SolidFigure) -> tuple[dict[str, Vec], list[list[str]]]:
    """The solid in the pose that reads best.

    A rhombus or parallelogram base keeps AB in front and gets the lean (angle at A) that
    keeps lines apart: with the textbook 60° a diagonal can be drawn upright under the apex,
    so SB, SO and SD fall on one another. A triangle base is turned about the vertical.
    """
    if (
        figure.base not in ("rhombus", "parallelogram")
        or len(figure.base_vertices) != 4
    ):
        points, faces = build_solid(figure)
        return _turn_for_view(figure, points, faces), faces
    corners = [
        *figure.base_vertices,
        *figure.top_vertices,
        *([figure.apex] if figure.apex else []),
    ]
    best: tuple[float, dict[str, Vec], list[list[str]]] | None = None
    for rank, lean in enumerate(_LEANS):
        points, faces = build_solid(figure, lean)
        edges, extra = _drawn_pairs(figure, points, faces)
        pairs = [tuple(sorted(key)) for key in edges] + extra
        # Ties go to the usual lean: each step down the list costs a little.
        score = _spread(points, pairs, 0.0, corners) - 0.02 * rank  # type: ignore[arg-type]
        if best is None or score > best[0] + 1e-9:
            best = (score, points, faces)
    assert best is not None
    return best[1], best[2]


def render_solid(figure: SolidFigure) -> Canvas:
    """Draw a pyramid, prism, box or tetrahedron."""
    points, faces = _build_for_view(figure)
    visible = _visible_faces(points, faces)
    flat = {name: project(p) for name, p in points.items()}
    fit = Fit(
        [x for x, _ in flat.values()],
        [y for _, y in flat.values()],
        (150, 60, 650, 530),
    )
    screen = {name: fit(*p) for name, p in flat.items()}
    canvas = Canvas()
    middle = _mean(list(points.values()))
    middle_screen = fit(*project(middle))

    edges: dict[frozenset[str], bool] = {}
    for face, seen in zip(faces, visible, strict=True):
        for start, end in zip(face, [*face[1:], face[0]], strict=True):
            key = frozenset((start, end))
            edges[key] = edges.get(key, False) or seen
    for key, seen in edges.items():
        a, b = sorted(key)
        canvas.line(
            screen[a],
            screen[b],
            "solid" if seen else "dashed",
            f"edge_{a}{b}".replace("'", "p"),
        )

    def segment_style(a: str, b: str) -> str:
        pa, pb = points[a], points[b]
        mid = _mean([pa, pb])
        for face, seen in zip(faces, visible, strict=True):
            corners = [points[n] for n in face]
            if (
                _on_face(pa, corners)
                and _on_face(pb, corners)
                and _on_face(mid, corners)
            ):
                if seen:
                    return "solid"
        return "dashed"

    _, extra = _drawn_pairs(figure, points, faces)
    for a, b in extra:
        canvas.line(
            screen[a], screen[b], segment_style(a, b), f"seg_{a}{b}".replace("'", "p")
        )
    drawn = {frozenset(key) for key in edges} | {frozenset(pair) for pair in extra}
    for rank, (first, midpoint, second) in enumerate(
        _drawn_midpoints(figure, points, drawn)
    ):
        # One stroke on both halves of the first midpoint's segment, two on the next, ...
        for end in (first, second):
            canvas.equal_marks(
                screen[end],
                screen[midpoint],
                count=rank % 3 + 1,
                name=f"equal_{midpoint}".replace("'", "p"),
            )
    for vertex, first, second in _right_angles(figure, points):
        canvas.right_angle(
            screen[vertex],
            screen[first],
            screen[second],
            size=10.0,
            name=f"right_{vertex}".replace("'", "p"),
        )
    for name, position in screen.items():
        canvas.point(name, *position, away=middle_screen)
    for vector in figure.vectors:
        ends = split_points(vector)
        if len(ends) == 2 and all(e in screen for e in ends):
            canvas.arrow(ends[0], ends[1])
    for length in figure.lengths:
        ends = split_points(length.edge)
        if len(ends) == 2 and all(e in screen for e in ends):
            canvas.edge_text(
                f"{fmt(length.value)} {figure.unit}",
                screen[ends[0]],
                screen[ends[1]],
                middle_screen,
            )
    canvas.settle_labels()
    return canvas
