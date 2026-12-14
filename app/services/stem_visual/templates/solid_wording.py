"""Pyramids, tetrahedra, prisms, boxes and cubes read from the wording, drawn by ``figure_ir``.

The reader fills a ``SolidFigure`` with what the text states: the vertex names, the base shape
("đáy là hình vuông", "tam giác vuông tại B"), where the apex stands ("SA ⊥ (ABCD)", "mặt bên
SAB vuông góc với đáy", "chóp đều"), the given lengths, and the auxiliary points (midpoints,
points dividing an edge, the centre of the base, centroids, feet of perpendiculars,
intersections), the segments and sections asked for. What the text leaves open (a base
"tứ giác" with no lengths) stays a sketch: the description says so and nothing is measured.
"""

from __future__ import annotations

import re

from app.services.figure_ir.models import FigureIR, SolidFigure, SolidLength, SolidPoint
from app.services.stem_visual.templates.figure_ir import (
    ParsedFigureIREvidence,
    evidence_from_ir,
)

_V = r"[A-Z]'?"
_PYRAMID = re.compile(
    r"(?:hình\s+chóp|khối\s+chóp|chóp)\s+(?:(?:tứ\s+giác|tam\s+giác)\s+)?(?:đều\s+)?([A-Z])\s*\.?\s*([A-Z]{3,4})\b"
    # "Cho S.ABCD có đáy ...": the dotted name alone is a pyramid.
    r"|(?<![A-Za-z'.])([A-Z])\.([A-Z]{3,4})(?![A-Za-z'.])"
)
_TETRAHEDRON = re.compile(
    r"(?:tứ\s+diện|khối\s+tứ\s+diện)\s+(?:đều\s+)?([A-Z])\s*\.?\s*([A-Z]{3})\b"
)
_PRISM = re.compile(
    rf"(?:lăng\s+trụ|hình\s+hộp|lập\s+phương|hộp\s+chữ\s+nhật)[^.]*?\b([A-Z]{{3,4}})\s*\.\s*((?:{_V}){{3,4}})"
)
_BARE = re.compile(
    r"hình\s+chóp\s+(tứ\s+giác|tam\s+giác)|hình\s+lập\s+phương|hình\s+hộp(?:\s+chữ\s+nhật)?|"
    r"lăng\s+trụ[^.]*?(?:tam\s+giác|tứ\s+giác|hình\s+(?:vuông|chữ\s+nhật|thoi|bình\s+hành|thang))",
)
# "đáy tam giác vuông cạnh góc vuông 3, 4": the legs of the right corner, in order.
_LEGS = re.compile(
    r"cạnh\s+góc\s+vuông\s+(?:là\s+|bằng\s+)?(\d+(?:[.,]\d+)?)\s*(?:,|và|;)\s*(\d+(?:[.,]\d+)?)"
)
_LENGTH = re.compile(
    rf"(?<![A-Za-z])({_V}{_V})\s*(?:=|bằng)\s*(\d+(?:[.,]\d+)?)\s*(cm|mm|dm|m)?\b"
)
_UNIT = re.compile(r"\d\s*(cm|mm|dm|m)\b")
# Base shapes: (pattern, shape). A pattern names the polygon (group "name") or follows "đáy";
# "tam giác SAB đều" is a side face, not the base.
_SHAPE = r"(?:(?:là|có)\s+)?(?:hình\s+|tam\s+giác\s+|tứ\s+giác\s+)?(?P<name>[A-Z]{3,4}\s+)?(?:là\s+)?"
_BASES: tuple[tuple[str, str], ...] = (
    (r"(?:hình\s+)?vuông(?!\s+góc|\s+tại|\s+cân)", "square"),
    (r"(?:hình\s+)?chữ\s+nhật", "rectangle"),
    (r"(?:hình\s+)?thoi", "rhombus"),
    (r"(?:hình\s+)?bình\s+hành", "parallelogram"),
    (r"(?:hình\s+)?thang", "trapezoid"),
    (
        r"(?:tam\s+giác\s+)?(?:vuông\s+cân|vuông)(?:\s+tại\s+(?P<at>[A-Z]))?(?!\s+góc)",
        "right_triangle",
    ),
    (r"(?:tam\s+giác\s+)?cân\s+tại\s+(?P<at>[A-Z])", "isosceles_triangle"),
    (r"(?:tam\s+giác\s+)?đều", "equilateral_triangle"),
)
_REGULAR_SOLID = (
    (r"chóp\s+tứ\s+giác\s+đều|lăng\s+trụ\s+tứ\s+giác\s+đều|lập\s+phương", "square"),
    (
        r"chóp\s+(?:tam\s+giác\s+)?đều|tứ\s+diện\s+đều|lăng\s+trụ\s+(?:tam\s+giác\s+)?đều",
        "equilateral_triangle",
    ),
    (r"hộp\s+chữ\s+nhật", "rectangle"),
    (r"hình\s+hộp(?!\s+chữ)", "parallelogram"),
)
_PERPENDICULAR = re.compile(
    rf"({_V}{_V})\s*(?:vuông\s+góc|⊥|\\perp|\\bot)\s*(?:với\s+)?(?:mặt\s+phẳng\s+)?(?:\(\s*[A-Z']+\s*\)|đáy|mặt\s+đáy)"
)
_SIDE_FACE = re.compile(
    r"(?:mặt\s+bên|mặt\s+phẳng)\s*\(?\s*([A-Z])([A-Z])([A-Z])\s*\)?\s*(?:vuông\s+góc|⊥|\\perp)\s*(?:với\s+)?"
    r"(?:mặt\s+phẳng\s+)?(?:\(\s*[A-Z]+\s*\)|đáy|mặt\s+đáy)"
)
_REGULAR = re.compile(r"chóp\s+(?:tứ\s+giác\s+|tam\s+giác\s+)?đều|tứ\s+diện\s+đều")
_HEIGHT = re.compile(
    r"chiều\s+cao\s+(?:của\s+(?:hình|khối)\s+\w+\s+)?(?:bằng|là|=)?\s*(\d+(?:[.,]\d+)?)"
)
_MIDPOINT_GROUP = re.compile(
    rf"(?<![A-Za-z])([A-Z](?:\s*,\s*[A-Z])+)\s+(?:lần\s+lượt\s+)?là\s+trung\s+điểm\s+(?:của\s+)?(?:các\s+cạnh\s+)?"
    rf"({_V}{_V}(?:\s*(?:,|và)\s*{_V}{_V})+)"
)
_MIDPOINT = re.compile(
    rf"(?<![A-Za-z])([A-Z])\s+(?:là\s+)?trung\s+điểm\s+(?:của\s+)?(?:cạnh\s+)?({_V}{_V})(?![A-Z'])"
)
_ON_EDGE = re.compile(
    rf"(?<![A-Za-z])([A-Z])\s+(?:là\s+(?:một\s+)?điểm\s+)?(?:thuộc|nằm\s+trên|trên)\s+(?:cạnh|đoạn)\s+({_V}{_V})(?![A-Z'])"
)
_RATIO = re.compile(
    r"(?<![A-Za-z])([A-Z]'?)([A-Z])\s*=\s*(\d+)\s*([A-Z])([A-Z]'?)(?![A-Z'])"
)
_CENTER = re.compile(
    r"(?<![A-Za-z])([A-Z])\s+là\s+tâm\s+(?:của\s+)?(?:mặt\s+)?(?:đáy|hình\s+(?:vuông|chữ\s+nhật|thoi|bình\s+hành)|tam\s+giác)"
)
_DIAGONALS = re.compile(
    rf"(?<![A-Za-z])([A-Z])\s*(?:=|là\s+giao\s+điểm\s+(?:của\s+)?(?:hai\s+đường\s+chéo\s+)?)\s*({_V}{_V})\s*(?:\\cap|∩|và)\s*({_V}{_V})"
)
_CENTROID = re.compile(
    r"(?<![A-Za-z])([A-Z])\s+là\s+trọng\s+tâm\s+(?:của\s+)?(?:tam\s+giác\s+)?([A-Z]'?[A-Z]'?[A-Z]'?)"
)
_FOOT = re.compile(
    rf"(?<![A-Za-z])([A-Z])\s+là\s+hình\s+chiếu(?:\s+vuông\s+góc)?\s+(?:của\s+)?({_V})\s+(?:lên|trên|xuống)\s+"
    rf"(?:đường\s+thẳng\s+|mặt\s+phẳng\s+|cạnh\s+)?\(?\s*((?:{_V}){{2,3}})\s*\)?"
)
_APEX_FOOT = re.compile(
    r"(?<![A-Za-z])([A-Z])\s+là\s+(?:hình\s+chiếu(?:\s+vuông\s+góc)?\s+của\s+[A-Z]\s+(?:lên|trên)\s+(?:mặt\s+phẳng\s+)?"
    r"(?:\(\s*[A-Z]+\s*\)|đáy)|chân\s+đường\s+cao)"
)
_SEGMENT_WORDS = re.compile(
    rf"(?:nối|đoạn(?:\s+thẳng)?|đường\s+chéo|độ\s+dài|khoảng\s+cách\s+giữa\s+hai\s+điểm)\s+({_V}{_V})(?![A-Z'])"
)
# "thiết diện MNP", "mặt phẳng (MNP)", "thiết diện của mặt phẳng qua M, N, P".
_SECTION = re.compile(
    r"(?:thiết\s+diện|mặt\s+phẳng)(?:\s+(?:của|tạo\s+bởi|cắt\s+bởi|đi|qua|mặt\s+phẳng))*\s*\(?\s*"
    r"((?:[A-Z]'?)(?:\s*,?\s*[A-Z]'?){2,3})(?![A-Za-z'])"
)
_CLAIM = re.compile(r"(?:chứng\s+minh|chứng\s+tỏ|\bCMR)\b[^.;?]*", re.IGNORECASE)
_VECTOR = re.compile(
    rf"\\overrightarrow\s*\{{\s*({_V}{_V})\s*\}}|vect[oơ]\s+({_V}{_V})(?![A-Z'])"
)


def parse_solid_evidence(text: str) -> ParsedFigureIREvidence:
    """Read the solid the wording describes, as a figure description.

    Args:
        text: The figure source.

    Returns:
        SUPPORTED evidence carrying the description, or UNSUPPORTED when the text names no
        pyramid, tetrahedron, prism, box or cube.
    """
    clean = text.replace("$", "").replace("\\'", "'").replace("{'}", "'")
    # What the student must prove is not given: it is neither drawn nor marked.
    clean = _CLAIM.sub("", clean)
    figure = _frame(clean)
    if figure is None:
        return ParsedFigureIREvidence()
    named = _vertices(figure)
    unit = _UNIT.search(clean)
    # Lengths carry the unit the text writes, and none when it writes none.
    figure.unit = unit.group(1) if unit else ""
    height = _HEIGHT.search(clean)
    if height and figure.kind != "tetrahedron":
        figure.height = float(height.group(1).replace(",", "."))
    if figure.kind in ("pyramid", "tetrahedron"):
        foot = _APEX_FOOT.search(clean)
        if foot and foot.group(1) not in named:
            figure.foot = foot.group(1)
            named.add(foot.group(1))
    points = _points(clean, named)
    extra_segments: list[str] = []
    centre = next(
        (
            p
            for p in points
            if p.kind in ("center", "intersection") and figure.foot in (None, p.name)
        ),
        None,
    )
    if figure.kind == "pyramid" and figure.apex_over == "center" and centre:
        # The centre of the base of a regular pyramid is the foot of its height.
        figure.foot = centre.name
        if centre.kind == "intersection":
            # O = AC ∩ BD: the two diagonals are part of the figure.
            extra_segments += ["".join(centre.of[:2]), "".join(centre.of[2:])]
    points = [p for p in points if p.name != figure.foot]
    if figure.foot:
        named.add(figure.foot)
    figure.points = points[:6]
    named |= {point.name for point in figure.points}
    lengths: list[SolidLength] = []
    for match in _LENGTH.finditer(clean):
        edge = match.group(1)
        ends = re.findall(r"[A-Z]'?", edge)
        if (
            len(set(ends)) == 2
            and set(ends) <= named
            and all(item.edge != edge for item in lengths)
        ):
            value = float(match.group(2).replace(",", "."))
            if figure.apex and figure.foot and set(ends) == {figure.apex, figure.foot}:
                figure.height = value
            lengths.append(SolidLength(edge=edge, value=value))
    legs = _LEGS.search(clean)
    if legs and figure.base == "right_triangle":
        corner = figure.right_at or figure.base_vertices[0]
        others = [name for name in figure.base_vertices if name != corner]
        for other, leg in zip(others, legs.groups(), strict=True):
            if all(set(_ends(item.edge)) != {corner, other} for item in lengths):
                lengths.append(
                    SolidLength(edge=corner + other, value=float(leg.replace(",", ".")))
                )
    height_value = _HEIGHT.search(clean)
    if height_value and figure.top_vertices and figure.kind == "prism":
        lateral = figure.base_vertices[0] + figure.top_vertices[0]
        if all(set(_ends(item.edge)) != set(_ends(lateral)) for item in lengths):
            lengths.append(
                SolidLength(
                    edge=lateral, value=float(height_value.group(1).replace(",", "."))
                )
            )
    figure.lengths = lengths[:8]
    edges = _edges(figure)
    figure.segments = list(
        dict.fromkeys(
            extra_segments
            + _segments(clean, named, edges, figure.points)
            + _projections(clean, figure)
        )
    )[:8]
    figure.sections = _sections(clean, named, figure.points)
    figure.vectors = list(
        dict.fromkeys(
            edge
            for match in _VECTOR.finditer(clean)
            for edge in [match.group(1) or match.group(2)]
            if set(re.findall(r"[A-Z]'?", edge)) <= named
        )
    )[:6]
    return evidence_from_ir(FigureIR(kind="solid", solid=figure), "solid_v2")


def _frame(clean: str) -> SolidFigure | None:
    """The solid, its vertex names, base shape and where the apex stands."""
    pyramid, tetrahedron, prism = (
        _PYRAMID.search(clean),
        _TETRAHEDRON.search(clean),
        _PRISM.search(clean),
    )
    if prism:
        bottom = list(prism.group(1))
        top = re.findall(r"[A-Z]'?", prism.group(2))
        if len(top) != len(bottom) or len(set(bottom + top)) != 2 * len(bottom):
            return None
        quad = len(bottom) == 4
        base_shape, right_at = _base_shape(clean, bottom)
        cube = bool(re.search(r"lập\s+phương", clean))
        kind = "cube" if cube else "box" if re.search(r"hình\s+hộp", clean) else "prism"
        base = (
            "square"
            if cube
            else _fit(base_shape, quad, "rectangle" if kind == "box" else None)
        )
        return SolidFigure(
            kind=kind,  # type: ignore[arg-type]
            base=base,  # type: ignore[arg-type]
            base_vertices=bottom,
            top_vertices=top,
            right_at=(
                right_at if right_at in bottom and base == "right_triangle" else None
            ),
            oblique=bool(re.search(r"lăng\s+trụ\s+xiên", clean)),
        )
    if pyramid or tetrahedron:
        match = pyramid or tetrahedron
        assert match is not None
        apex = match.group(1) or match.group(3)
        base_names = list(match.group(2) or match.group(4))
        # "Tứ diện ABCD" is drawn with A on top of the face BCD, "tứ diện SABC" with S on top.
        if apex in base_names or len(set(base_names)) != len(base_names):
            return None
        quad = len(base_names) == 4
        base_shape, right_at = _base_shape(clean, base_names)
        base = _fit(base_shape, quad, None)
        figure = SolidFigure(
            kind="tetrahedron" if tetrahedron and not pyramid else "pyramid",
            base=base,  # type: ignore[arg-type]
            base_vertices=base_names,
            apex=apex,
            right_at=(
                right_at
                if right_at in base_names
                and base in ("right_triangle", "isosceles_triangle")
                else None
            ),
        )
        _stand_apex(clean, figure)
        return figure
    bare = _BARE.search(clean)
    if not bare:
        return None
    # A solid named only by its kind ("hình lập phương"): the textbook names its vertices.
    word = bare.group(0)
    if "chóp" in word:
        quad = "tứ" in word
        base_shape, _ = _base_shape(clean, list("ABCD" if quad else "ABC"))
        figure = SolidFigure(
            kind="pyramid",
            base=_fit(base_shape, quad, None),  # type: ignore[arg-type]
            base_vertices=list("ABCD" if quad else "ABC"),
            apex="S",
        )
        _stand_apex(clean, figure)
        return figure
    quad = "tam giác" not in word
    bottom = list("ABCD" if quad else "ABC")
    base_shape, right_at = _base_shape(clean, bottom)
    cube = "lập phương" in word
    kind = "cube" if cube else "box" if "hộp" in word else "prism"
    base = (
        "square"
        if cube
        else _fit(base_shape, quad, "rectangle" if kind == "box" else None)
    )
    return SolidFigure(
        kind=kind,  # type: ignore[arg-type]
        base=base,  # type: ignore[arg-type]
        base_vertices=bottom,
        top_vertices=[f"{name}'" for name in bottom],
        right_at=right_at if right_at in bottom and base == "right_triangle" else None,
    )


def _base_shape(clean: str, base: list[str]) -> tuple[str | None, str | None]:
    """The base shape the text states, and the right-angle (or apex) vertex of a triangle."""
    for pattern, shape in _REGULAR_SOLID:
        if re.search(pattern, clean) and (shape == "equilateral_triangle") == (
            len(base) == 3
        ):
            return shape, None
    quads = ("square", "rectangle", "rhombus", "parallelogram", "trapezoid")
    for pattern, shape in _BASES:
        if (shape in quads) != (len(base) == 4):
            continue
        for match in re.finditer(r"đáy\s+" + _SHAPE + pattern, clean):
            name = (match.group("name") or "").strip()
            if not name or set(name) <= set(base):
                return shape, match.groupdict().get("at")
        for match in re.finditer(
            r"(?:tam\s+giác|tứ\s+giác|hình\s+\w+)?\s*(?P<name>[A-Z]{3,4})\s+(?:là\s+)?"
            + pattern,
            clean,
        ):
            if set(match.group("name")) == set(base):
                return shape, match.groupdict().get("at")
    return None, None


def _fit(shape: str | None, quad: bool, default: str | None) -> str:
    """The stated base shape when it has the right number of vertices, else a sketch shape."""
    quads = ("square", "rectangle", "rhombus", "parallelogram", "trapezoid")
    if shape and (shape in quads) == quad:
        return shape
    return default or ("parallelogram" if quad else "triangle")


def _stand_apex(clean: str, figure: SolidFigure) -> None:
    """Where the apex stands: over a vertex, the midpoint of an edge, or the centre."""
    apex = figure.apex or ""
    for match in _PERPENDICULAR.finditer(clean):
        ends = re.findall(r"[A-Z]'?", match.group(1))
        if apex in ends:
            other = next(name for name in ends if name != apex)
            if other in figure.base_vertices:
                figure.apex_over, figure.apex_ref = "vertex", other
                return
            if len(other) == 1 and not figure.foot:
                # "SO ⊥ (ABCD)": O is the foot of the height (the centre unless stated).
                figure.foot = other
    face = _SIDE_FACE.search(clean)
    if face and apex in face.groups():
        edge = [name for name in face.groups() if name != apex]
        if len(edge) == 2 and set(edge) <= set(figure.base_vertices):
            figure.apex_over, figure.apex_ref = "midpoint", "".join(edge)
            return
    figure.apex_over = "center"


def _vertices(figure: SolidFigure) -> set[str]:
    return (
        set(figure.base_vertices)
        | set(figure.top_vertices)
        | ({figure.apex} if figure.apex else set())
    )


def _ends(edge: str) -> list[str]:
    return re.findall(r"[A-Z]'?", edge)


def _points(clean: str, named: set[str]) -> list[SolidPoint]:
    points: dict[str, SolidPoint] = {}

    def add(point: SolidPoint) -> None:
        if (
            point.name not in named
            and point.name not in points
            and set(point.of) <= named | set(points)
        ):
            points[point.name] = point

    for match in _MIDPOINT_GROUP.finditer(clean):
        names = re.findall(r"[A-Z]", match.group(1))
        edges = re.findall(r"[A-Z]'?[A-Z]'?", match.group(2))
        for name, edge in zip(names, edges, strict=False):
            add(SolidPoint(name=name, kind="midpoint", of=_ends(edge)))
    for match in _MIDPOINT.finditer(clean):
        add(SolidPoint(name=match.group(1), kind="midpoint", of=_ends(match.group(2))))
    ratios = {
        (m.group(1), m.group(2), m.group(4), m.group(5)): int(m.group(3))
        for m in _RATIO.finditer(clean)
    }
    for match in _ON_EDGE.finditer(clean):
        name, (start, end) = match.group(1), _ends(match.group(2))
        ratio = None
        for (a, p, q, b), k in ratios.items():
            # "SM = 2MA": M divides SA with SM/SA = 2/3.
            if p == q == name and {a, b} == {start, end} and k > 0:
                ratio = k / (k + 1) if a == start else 1 / (k + 1)
        add(SolidPoint(name=name, kind="on_segment", of=[start, end], ratio=ratio))
    for match in _DIAGONALS.finditer(clean):
        add(
            SolidPoint(
                name=match.group(1),
                kind="intersection",
                of=_ends(match.group(2)) + _ends(match.group(3)),
            )
        )
    for match in _CENTER.finditer(clean):
        add(SolidPoint(name=match.group(1), kind="center", of=[]))
    for match in _CENTROID.finditer(clean):
        add(SolidPoint(name=match.group(1), kind="centroid", of=_ends(match.group(2))))
    for match in _FOOT.finditer(clean):
        target = _ends(match.group(3))
        add(SolidPoint(name=match.group(1), kind="foot", of=[match.group(2), *target]))
    return list(points.values())


def _edges(figure: SolidFigure) -> set[frozenset[str]]:
    base, top = figure.base_vertices, figure.top_vertices
    ring = [frozenset((base[i], base[(i + 1) % len(base)])) for i in range(len(base))]
    ring += [frozenset((top[i], top[(i + 1) % len(top)])) for i in range(len(top))]
    ring += [frozenset((b, t)) for b, t in zip(base, top, strict=False)]
    ring += [frozenset((figure.apex, b)) for b in base] if figure.apex else []
    return set(ring)


def _segments(
    clean: str, named: set[str], edges: set[frozenset[str]], points: list[SolidPoint]
) -> list[str]:
    auxiliary = {point.name for point in points}
    found: list[str] = []
    candidates = [m.group(1) for m in _SEGMENT_WORDS.finditer(clean)]
    # Any segment through an auxiliary point the text names ("SO", "AH", "MN").
    candidates += [
        m.group(0)
        for m in re.finditer(r"(?<![A-Za-z(])[A-Z]'?[A-Z]'?(?![A-Za-z'(])", clean)
    ]
    for candidate in candidates:
        ends = _ends(candidate)
        if len(ends) != 2 or ends[0] == ends[1] or not set(ends) <= named:
            continue
        if frozenset(ends) in edges or _along_edge(ends, points):
            continue
        through_auxiliary = bool(set(ends) & auxiliary)
        if through_auxiliary or candidate in [
            m.group(1) for m in _SEGMENT_WORDS.finditer(clean)
        ]:
            if candidate not in found and candidate[::-1] not in found:
                found.append(candidate)
    for point in points:
        # A foot is drawn with the perpendicular that defines it.
        if point.kind == "foot" and point.of and point.of[0] + point.name not in found:
            found.append(point.of[0] + point.name)
    return found


_ANGLE_WITH_BASE = re.compile(
    r"góc\s+giữa\s+(?:đường\s+thẳng\s+|cạnh\s+(?:bên\s+)?)?([A-Z]'?)([A-Z]'?)\s+và\s+(?:mặt\s+)?(?:đáy|mặt\s+phẳng\s+(?:đáy|\(\s*[A-Z]+\s*\)))"
)


def _projections(clean: str, figure: SolidFigure) -> list[str]:
    """The projection of a lateral edge on the base, for "góc giữa SC và đáy"."""
    if not figure.apex:
        return []
    foot = figure.foot or (figure.apex_ref if figure.apex_over == "vertex" else None)
    found = []
    for match in _ANGLE_WITH_BASE.finditer(clean):
        ends = list(match.groups())
        if figure.apex in ends and foot:
            other = next(name for name in ends if name != figure.apex)
            if other != foot and other in figure.base_vertices:
                found.append(foot + other)
    return found


def _along_edge(ends: list[str], points: list[SolidPoint]) -> bool:
    """A piece of an edge (SM with M on SC) is already drawn by the edge."""
    on_edge = {
        p.name: set(p.of) for p in points if p.kind in ("midpoint", "on_segment")
    }
    first, second = ends
    return (first in on_edge and second in on_edge[first]) or (
        second in on_edge and first in on_edge[second]
    )


def _sections(clean: str, named: set[str], points: list[SolidPoint]) -> list[list[str]]:
    sections: list[list[str]] = []
    for match in _SECTION.finditer(clean):
        names = _ends(match.group(1).replace(",", "").replace(" ", ""))
        if (
            len(set(names)) == len(names)
            and set(names) <= named
            and set(names) & {p.name for p in points}
        ):
            sections.append(names)
    return sections[:2]
