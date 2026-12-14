"""Coordinates in the plane and in space, read from the wording and drawn by ``figure_ir``.

Every number drawn comes from the text: points ``A(1; 2)`` or ``A(1, 2, 3)``, vectors
``\\vec a = (3; 0)``, planes ``(P): x + y + z - 6 = 0``, lines ``d: (x, y, z) = (1, 0, 2) +
t(2, 1, -1)`` or ``x = 1 + 2t, y = t, z = 2 - t``, projections onto the axes and the
coordinate planes, a feet of a perpendicular, the fourth vertex of a parallelogram, a point
dividing a vector, and points ``(n, f(n))`` for listed ``n``. A triangle given without
coordinates is sketched in a generic position: no data is invented, only a shape.
"""

from __future__ import annotations

import math
import re

from app.services.figure_ir.graph_math import compile_expression
from app.services.figure_ir.models import (
    CoordPoint,
    FigureIR,
    OxyFigure,
    OxyzFigure,
    OxyzLine,
    OxyzPlane,
    SpacePoint,
)
from app.services.stem_visual.templates.figure_ir import (
    ParsedFigureIREvidence,
    evidence_from_ir,
)

Coordinates = tuple[float, ...]

_NUMBER = r"[+-]?\s*\d+(?:[.,]\d+)?"
_INT = r"[+-]?\s*\d+"
_NAME = r"([A-Z]\d?'?)"
# A(1; 2) or A(1; 2; 3): decimals may use a comma.
_POINT = re.compile(
    rf"(?<![A-Za-z]){_NAME}\s*\(\s*({_NUMBER})\s*;\s*({_NUMBER})(?:\s*;\s*({_NUMBER}))?\s*\)"
)
# A(1, 2) or A(1, 2, 3): integers only, the comma separates coordinates.
_POINT_COMMA = re.compile(
    rf"(?<![A-Za-z]){_NAME}\s*\(\s*({_INT})\s*,\s*({_INT})(?:\s*,\s*({_INT}))?\s*\)"
)
_VECTOR = re.compile(
    r"(?:vect[oơ]|vector|\\overrightarrow\s*\{?|\\vec\s*\{?)\s*([A-Z]\d?)\s*([A-Z]\d?)",
    re.I,
)
_VECTOR_DEF = re.compile(
    rf"(?:\\vec\s*\{{?|\\overrightarrow\s*\{{?|vect[oơ]\s*)([a-zA-Z])\}}?\s*=\s*\(\s*({_NUMBER})\s*[,;]\s*"
    rf"({_NUMBER})(?:\s*[,;]\s*({_NUMBER}))?\s*\)"
)
_DIVIDED = re.compile(
    r"\\+overrightarrow\s*\{([A-Z])([A-Z])\}\s*=\s*\\+frac(?:\{(\d+)\}\{(\d+)\}|(\d)(\d))\s*"
    r"\\+overrightarrow\s*\{([A-Z])([A-Z])\}"
)
_MOTION = re.compile(
    r"\b(?:đi|di\s+chuyển|chuyển\s+động)\s+từ\s+([A-Z])\s*\([^)]*\)\s+đến\s+([A-Z])",
    re.I,
)
_PROJECTION = re.compile(
    r"hình\s+chiếu(?:\s+vuông\s+góc)?(?:\s+([A-Z]\d?'?))?\s+của\s+([A-Z](?:\s*(?:,|và)\s*[A-Z])*)\s+"
    r"(?:lên|trên|xuống)\s+(?:mặt\s+phẳng\s+|trục\s+|đường\s+thẳng\s+)?"
    r"((?:Ox[yz]?|Oy[z]?|Oz|[A-Z]{2})(?:\s*(?:,|và)\s*(?:Ox[yz]?|Oy[z]?|Oz))*)",
    re.I,
)
_PARALLELOGRAM = re.compile(r"hình\s+bình\s+hành\s+([A-Z])([A-Z])([A-Z])([A-Z])", re.I)
_TRIANGLE = re.compile(r"tam\s+giác\s+([A-Z])([A-Z])([A-Z])\b")
_MIDPOINTS = re.compile(
    r"(?<![A-Za-z])([A-Z](?:\s*,\s*[A-Z])*)\s+(?:lần\s+lượt\s+)?là\s+trung\s+điểm(?:\s+(?:của|các\s+cạnh))?\s+"
    r"([A-Z]{2}(?:\s*(?:,|và)\s*[A-Z]{2})*)"
)
_CENTROID = re.compile(r"(?<![A-Za-z])([A-Z])\s+là\s+trọng\s+tâm")
_SEQUENCE = re.compile(r"\(\s*n\s*[,;]\s*([^()]*(?:\([^()]*\))?[^()]*?)\s*\)")
_SEQUENCE_VALUES = re.compile(r"\bn\s*=\s*((?:-?\d+\s*[,;]\s*)+-?\d+)")
_LINE_VECTOR = re.compile(
    rf"(?:([a-zA-Z](?:_?\{{?\d\}}?)?)\s*:\s*)?\(\s*x\s*,\s*y\s*,\s*z\s*\)\s*=\s*\(\s*({_NUMBER})\s*,\s*({_NUMBER})\s*,"
    rf"\s*({_NUMBER})\s*\)\s*\+\s*[ts]\s*\(\s*({_NUMBER})\s*,\s*({_NUMBER})\s*,\s*({_NUMBER})\s*\)"
)
_PARAMETRIC = re.compile(
    rf"\b([xyz])\s*=\s*({_NUMBER})?\s*(?:([+-])?\s*(\d+(?:[.,]\d+)?)?\s*\*?\s*t)\b"
)
_PARAMETER_MARKS = re.compile(r"\bt\s*=\s*((?:-?\d+\s*[,;]\s*)*-?\d+)")
# A linear equation in x, y, z with a number on the right: a plane in space.
_EQUATION = re.compile(
    r"(?<![\w\\])((?:[+-]?\s*(?:\d+(?:[.,]\d+)?\s*)?[xyz]|[+-]?\s*\d+(?:[.,]\d+)?)"
    r"(?:\s*[+-]\s*(?:(?:\d+(?:[.,]\d+)?\s*)?[xyz]|\d+(?:[.,]\d+)?))*)\s*=\s*"
    r"([+-]?\s*\d+(?:[.,]\d+)?)(?![\d.,]*\s*(?:[-+*/]\s*[\dxyzts(]|[xyzts]))"
)
_PLANE_NAME = re.compile(r"(?:\(\s*([A-Za-zα-ωΑ-Ω]\d?)\s*\)|\b([PQR]\d?))\s*:?\s*$")

_OTHER_DIAGRAMS = re.compile(
    r"đồ\s+thị|hàm\s+số|đường\s+tròn|elip|hypebol|parabol|mặt\s+cầu", re.I
)
_SPACE_WORDS = re.compile(
    r"\bOxyz\b|không\s+gian|tọa\s+độ|vect[oơ]|vector|\\overrightarrow|\\vec|\bO[xyz]\b|\bOxy\b|"
    r"tứ\s+diện|biểu\s+diễn|mặt\s+phẳng|đường\s+thẳng",
    re.I,
)
_PLANE_WORDS = re.compile(
    r"\bOxy\b|tọa\s+độ|vect[oơ]|vector|\\overrightarrow|\\vec", re.I
)

# A generic, scalene triangle for figures given without coordinates.
_SKETCH_TRIANGLE = ((0.0, 0.0), (6.0, 0.0), (2.0, 4.0))
_AXES_3D = {"Ox": (1, 0, 0), "Oy": (0, 1, 0), "Oz": (0, 0, 1)}
_PLANES_3D = {"Oxy": 2, "Oyz": 0, "Oxz": 1}


def _number(text: str) -> float:
    return float(text.replace(" ", "").replace(",", "."))


def in_space(text: str) -> bool:
    """Whether the wording is about coordinates in space (read before plane lines)."""
    clean = text.replace("$", "")
    if re.search(r"\bOxyz\b|không\s+gian|\(\s*x\s*,\s*y\s*,\s*z\s*\)", clean, re.I):
        return True
    # An equation in z ("z = 2", "x + y - z = 0") is a plane in space.
    if any("z" in match.group(1) for match in _EQUATION.finditer(clean)):
        return True
    return any(
        match.group(4) is not None
        for pattern in (_POINT, _POINT_COMMA)
        for match in pattern.finditer(clean)
    )


def parse_coordinate_evidence(text: str, hint: str = "") -> ParsedFigureIREvidence:
    """Read the coordinate figure the wording gives, as a figure description.

    Args:
        text: The figure source (stem, or hidden figure data).
        hint: The stem when the figure data are hidden: only the vectors it names are read.

    Returns:
        SUPPORTED evidence carrying the description, or UNSUPPORTED when the text gives no
        coordinate figure.
    """
    if _OTHER_DIAGRAMS.search(text):
        return ParsedFigureIREvidence()
    clean = text.replace("$", "")
    points = _points(clean)
    if points is None:
        return ParsedFigureIREvidence(
            detail_code="CONFLICTING_POINT_COORDINATES",
            reason="A point has two different coordinates",
        )
    lines = _space_lines(clean)
    planes = (
        _planes(clean)
        if (lines or in_space(clean) or any(len(p) == 3 for p in points.values()))
        else []
    )
    for index, t in enumerate(parameter_marks(clean)[:4] if lines else ()):
        line = lines[0]
        points.setdefault(
            f"M{index}",
            (line.x0 + t * line.u, line.y0 + t * line.v, line.z0 + t * line.w),
        )
    vector_defs = list(_VECTOR_DEF.finditer(clean))
    if not points and vector_defs:
        dimension = 3 if vector_defs[0].group(4) is not None else 2
        points["O"] = (0.0,) * dimension
        for match in vector_defs:
            points[match.group(1).upper()] = tuple(
                _number(match.group(i)) for i in range(2, dimension + 2)
            )
    if not points:
        points.update(_sequence_points(clean))
    sketch = not points and not lines and not planes
    if sketch:
        points.update(_sketch_triangle(clean))
        if not points or not _VECTOR.search(clean):
            return ParsedFigureIREvidence()
    dimensions = {len(value) for value in points.values()} | (
        {3} if lines or planes else set()
    )
    if len(dimensions) != 1:
        return ParsedFigureIREvidence(
            detail_code="MIXED_COORDINATE_DIMENSIONS",
            reason="Point coordinates mix Oxy and Oxyz dimensions",
        )
    dimension = dimensions.pop()
    words = _SPACE_WORDS if dimension == 3 else _PLANE_WORDS
    given_equations = bool(lines or planes)
    if not (
        sketch
        or vector_defs
        or given_equations
        or words.search(clean)
        or _SEQUENCE.search(clean)
    ):
        return ParsedFigureIREvidence()
    if len(points) > 10 or any(abs(v) > 1_000_000 for p in points.values() for v in p):
        return ParsedFigureIREvidence(
            detail_code="COORDINATE_RANGE_UNSUPPORTED",
            reason="Too many points or coordinates outside supported drawing range",
        )
    vectors = [("O", match.group(1).upper()) for match in vector_defs if "O" in points]
    segments: list[str] = []
    polygons: list[str] = []
    _divide(clean, points, vectors)
    _complete_parallelogram(clean, points, polygons)
    if sketch:
        polygons.append("".join(name for name in points if len(name) == 1)[:3])
    _projections(clean, points, segments)
    if not sketch:
        _constructions(clean, points, segments, polygons)
        if len(points) > 10:
            return ParsedFigureIREvidence(
                detail_code="COORDINATE_RANGE_UNSUPPORTED",
                reason="Too many points or coordinates outside supported drawing range",
            )
    vectors += _named_vectors(clean + " " + hint, points)
    vectors += _listed_vectors(_plain_vectors(clean), points)
    motion = _MOTION.search(clean)
    if motion and not vectors and {motion.group(1), motion.group(2)} <= set(points):
        vectors.append((motion.group(1), motion.group(2)))
    vector_names = list(dict.fromkeys(a + b for a, b in vectors))
    if len(planes) >= 2 and not lines and re.search(r"giao\s+tuyến", clean, re.I):
        meet = _intersection(planes[0], planes[1])
        if meet is not None:
            lines.append(meet)
    if dimension == 2:
        figure = FigureIR(
            kind="oxy",
            oxy=OxyFigure(
                axes=not sketch,
                points=[CoordPoint(name=n, x=v[0], y=v[1]) for n, v in points.items()],
                segments=list(dict.fromkeys(segments))[:12],
                vectors=vector_names[:8],
                polygons=list(dict.fromkeys(polygons))[:3],
            ),
        )
    else:
        figure = FigureIR(
            kind="oxyz",
            oxyz=OxyzFigure(
                points=[
                    SpacePoint(name=n, x=v[0], y=v[1], z=v[2])
                    for n, v in points.items()
                ],
                segments=segments,
                vectors=vector_names[:6],
                polygons=polygons,
                planes=planes[:2],
                lines=lines[:2],
            ),
        )
    return evidence_from_ir(figure, "coordinate_v2")


def solved_coordinate_points(text: str) -> dict[str, Coordinates] | None:
    """Exact coordinates of every point a coordinate figure's wording fixes, without drawing.

    The given points ``A(1; 2)`` and the points built from them (midpoints, feet of
    altitudes, reflections, centroids, vector relations, a parallelogram's fourth vertex,
    projections). Used to check a keyed answer against the figure.

    Args:
        text: The figure source.

    Returns:
        Point name -> coordinates; None when the text gives no coordinate points, a point
        has two coordinates, or it is not a coordinate figure.
    """
    if not text or _OTHER_DIAGRAMS.search(text):
        return None
    clean = text.replace("$", "")
    points = _points(clean)
    if not points:
        return None
    if len({len(value) for value in points.values()}) != 1:
        return None
    segments: list[str] = []
    polygons: list[str] = []
    _divide(clean, points, [])
    _complete_parallelogram(clean, points, polygons)
    _projections(clean, points, segments)
    _constructions(clean, points, segments, polygons)
    return points


def _points(clean: str) -> dict[str, Coordinates] | None:
    matches = list(_POINT.finditer(clean))
    matches += [
        m
        for m in _POINT_COMMA.finditer(clean)
        if not any(m.start() < e.end() and e.start() < m.end() for e in matches)
    ]
    points: dict[str, Coordinates] = {}
    for match in sorted(matches, key=lambda m: m.start()):
        size = 3 if match.group(4) is not None else 2
        value = tuple(_number(match.group(i)) for i in range(2, size + 2))
        if points.get(match.group(1), value) != value:
            return None
        points[match.group(1)] = value
    return points


def _named_vectors(text: str, points: dict[str, Coordinates]) -> list[tuple[str, str]]:
    return list(
        dict.fromkeys(
            (m.group(1).upper(), m.group(2).upper())
            for m in _VECTOR.finditer(text)
            if {m.group(1).upper(), m.group(2).upper()} <= set(points)
            and m.group(1).upper() != m.group(2).upper()
        )
    )


def _divide(
    clean: str, points: dict[str, Coordinates], vectors: list[tuple[str, str]]
) -> None:
    """``\\overrightarrow{AM} = \\frac13 \\overrightarrow{AB}`` places M on AB."""
    match = _DIVIDED.search(clean)
    if not match:
        return
    origin, target = match.group(1, 2)
    start, end = match.group(7, 8)
    numerator = int(match.group(3) or match.group(5))
    denominator = int(match.group(4) or match.group(6))
    if (
        origin == start
        and {start, end} <= set(points)
        and target not in points
        and denominator
    ):
        ratio = numerator / denominator
        points[target] = tuple(
            a + ratio * (b - a) for a, b in zip(points[start], points[end], strict=True)
        )
        vectors += [(origin, target), (start, end)]


def _complete_parallelogram(
    clean: str, points: dict[str, Coordinates], polygons: list[str]
) -> None:
    """The missing vertex of a parallelogram ABCD from the three given ones."""
    match = _PARALLELOGRAM.search(clean)
    if not match:
        return
    names = [name.upper() for name in match.groups()]
    missing = [index for index, name in enumerate(names) if name not in points]
    if len(missing) == 1:
        index = missing[0]
        before, opposite, after = (names[(index + k) % 4] for k in (-1, 2, 1))
        points[names[index]] = tuple(
            a + c - b
            for a, b, c in zip(
                points[before], points[opposite], points[after], strict=True
            )
        )
    if not missing or len(missing) == 1:
        polygons.append("".join(names))


def _projections(
    clean: str, points: dict[str, Coordinates], segments: list[str]
) -> None:
    """Projections onto axes, coordinate planes or a line AB, each joined to its point."""
    for match in _PROJECTION.finditer(clean):
        given_name, sources, targets = match.group(1), match.group(2), match.group(3)
        named_before = re.search(
            r"(?<![A-Za-z])([A-Z]\d?'?)\s+là\s+$", clean[: match.start()]
        )
        if given_name is None and named_before:
            given_name = named_before.group(1)
        names = [name for name in re.findall(r"[A-Z]", sources) if name in points]
        for target in re.split(r"\s*(?:,|và)\s*", targets):
            for name in names:
                foot = _foot(points[name], target, points)
                if foot is None:
                    continue
                label = (
                    given_name
                    if given_name and len(names) == 1
                    else _free_name(name, points)
                )
                if label is None or label in points:
                    continue
                points[label] = foot
                segments.append(name + label)
                if re.fullmatch(r"[A-Z]{2}", target):
                    segments.append(target)


_P = r"([A-Z]\d?'?)"
_PAIR = r"([A-Z]\d?)([A-Z]\d?)(?![a-zà-ỹđ\d])"
_C_MIDPOINT = re.compile(
    rf"(?<![A-Za-z]){_P}\s+là\s+trung\s+điểm\s+(?:của\s+)?(?:(?:đoạn|cạnh)\s+(?:thẳng\s+)?)?{_PAIR}"
)
_C_FOOT = re.compile(
    rf"(?<![A-Za-z]){_P}\s+là\s+(?:chân\s+đường\s+(?:cao|vuông\s+góc)|hình\s+chiếu(?:\s+vuông\s+góc)?)\s+"
    rf"(?:(?:kẻ|hạ)\s+)?(?:từ|của)\s+(?:(?:đỉnh|điểm)\s+)?{_P}\s+(?:xuống|lên|trên|tới|đến)\s+"
    rf"(?:(?:cạnh|đường\s+thẳng|đoạn\s+thẳng|đoạn)\s+)?{_PAIR}"
)
_C_REFLECT_LINE = re.compile(
    rf"(?<![A-Za-z]){_P}\s+(?:là\s+)?(?:điểm\s+)?đối\s+xứng\s+(?:của|với)\s+(?:điểm\s+)?{_P}\s+qua\s+"
    rf"(?:đường\s+thẳng\s+|cạnh\s+)?{_PAIR}"
)
_C_REFLECT_POINT = re.compile(
    rf"(?<![A-Za-z]){_P}\s+(?:là\s+)?(?:điểm\s+)?đối\s+xứng\s+(?:của|với)\s+(?:điểm\s+)?{_P}\s+qua\s+"
    rf"(?:(?:điểm|trung\s+điểm|tâm)\s+)?{_P}(?![A-Za-z])"
)
_C_CENTROID = re.compile(
    rf"(?<![A-Za-z]){_P}\s+là\s+trọng\s+tâm\s+(?:của\s+)?(?:tam\s+giác\s+)?([A-Z])([A-Z])([A-Z])(?![A-Za-z])"
)
_C_VECTOR_HEAD = re.compile(rf"vectơ\s+{_PAIR}\s*=\s*")
_C_VECTOR_TERM = re.compile(
    r"\s*([+-])?\s*(\d+(?:[.,]\d+)?(?:\s*/\s*\d+)?)?\s*\.?\s*vectơ\s+([A-Z]\d?)([A-Z]\d?)(?![a-zà-ỹđ\d])"
)
_C_DRAW_SEGMENTS = re.compile(
    r"(?i:vẽ|nối|dựng)\s+(?:(?i:các)\s+)?(?i:đoạn\s+thẳng|đoạn|cạnh|đường\s+thẳng)\s+"
    r"([A-Z]\d?[A-Z]\d?(?:\s*(?:,|và)\s*[A-Z]\d?[A-Z]\d?)*)"
)
_C_DRAW_POLYGON = re.compile(
    r"(?i:vẽ|dựng|nối)\s+(?i:tam\s+giác|tứ\s+giác|hình\s+bình\s+hành)\s+([A-Z]{3,4})(?![A-Za-z])"
)


_C_VECTOR_LIST = re.compile(
    r"(?i:các\s+)?vectơ\s+([A-Z]\d?[A-Z]\d?(?:\s*(?:,|và)\s*(?:vectơ\s+)?[A-Z]\d?[A-Z]\d?)+)(?![a-zà-ỹđ])"
)


def _listed_vectors(text: str, points: dict[str, Coordinates]) -> list[tuple[str, str]]:
    """Every vector of a list such as ``các vectơ BC, AN và AK``."""
    found: list[tuple[str, str]] = []
    for m in _C_VECTOR_LIST.finditer(text):
        for pair in re.findall(r"[A-Z]\d?[A-Z]\d?", m.group(1)):
            names = re.findall(r"[A-Z]\d?", pair)
            if len(names) == 2 and names[0] != names[1] and set(names) <= set(points):
                found.append((names[0], names[1]))
    return found


def _plain_vectors(text: str) -> str:
    """LaTeX vectors and fractions written as words: ``vectơ AB``, ``1/2``."""
    text = re.sub(
        r"\\+(?:overrightarrow|vec)\s*\{\s*([A-Z]\d?)\s*([A-Z]\d?)\s*\}",
        r"vectơ \1\2",
        text,
    )
    text = re.sub(r"\\+[dt]?frac\s*\{\s*(\d+)\s*\}\s*\{\s*(\d+)\s*\}", r"\1/\2", text)
    text = re.sub(r"\\+[dt]?frac\s*(\d)(\d)", r"\1/\2", text)
    text = re.sub(r"\bvector\b|\bvecto\b", "vectơ", text, flags=re.I)
    return re.sub(r"vectơ(?:\s+vectơ)+", "vectơ", text)


def _coefficient(text: str | None) -> float:
    if not text:
        return 1.0
    if "/" in text:
        numerator, denominator = text.split("/")
        return _number(numerator) / _number(denominator)
    return _number(text)


def _vector_relation(text: str, points: dict[str, Coordinates]) -> bool:
    """``vectơ AD = vectơ AB + vectơ AC`` or ``vectơ AN = 2 vectơ BC`` places the new end point."""
    placed = False
    for head in _C_VECTOR_HEAD.finditer(text):
        start, end = head.group(1), head.group(2)
        position = head.end()
        terms: list[tuple[float, str, str]] = []
        while (term := _C_VECTOR_TERM.match(text, position)) is not None:
            if terms and term.group(1) is None:
                break
            sign = -1.0 if term.group(1) == "-" else 1.0
            terms.append(
                (sign * _coefficient(term.group(2)), term.group(3), term.group(4))
            )
            position = term.end()
        if not terms or not all({p, q} <= set(points) for _, p, q in terms):
            continue
        size = len(next(iter(points.values())))
        total = [
            sum(k * (points[q][i] - points[p][i]) for k, p, q in terms)
            for i in range(size)
        ]
        if start in points and end not in points:
            points[end] = tuple(
                round(s + t, 9) for s, t in zip(points[start], total, strict=True)
            )
            placed = True
        elif end in points and start not in points:
            points[start] = tuple(
                round(e - t, 9) for e, t in zip(points[end], total, strict=True)
            )
            placed = True
    return placed


def _constructions(
    clean: str, points: dict[str, Coordinates], segments: list[str], polygons: list[str]
) -> None:
    """Points built from the given ones (Vectors chapter): midpoints, feet of altitudes,
    reflections, centroids and points fixed by a vector relation; then the segments and
    polygons the text asks to draw. Each step may use points placed by an earlier one.
    """
    text = _plain_vectors(clean)

    def place(name: str, value: Coordinates) -> bool:
        if name in points:
            return False
        points[name] = tuple(round(v, 9) for v in value)
        return True

    for _ in range(6):
        placed = False
        for m in _C_MIDPOINT.finditer(text):
            name, a, b = m.groups()
            if {a, b} <= set(points):
                placed |= place(
                    name,
                    tuple(
                        (p + q) / 2 for p, q in zip(points[a], points[b], strict=True)
                    ),
                )
        for m in _MIDPOINTS.finditer(text):
            for name, side in zip(
                re.findall(r"[A-Z]", m.group(1)),
                re.findall(r"[A-Z]{2}", m.group(2)),
                strict=False,
            ):
                if {side[0], side[1]} <= set(points):
                    a, b = points[side[0]], points[side[1]]
                    placed |= place(
                        name, tuple((p + q) / 2 for p, q in zip(a, b, strict=True))
                    )
        for m in _C_FOOT.finditer(text):
            name, source, a, b = m.groups()
            if {source, a, b} <= set(points) and name not in points:
                foot = _foot(points[source], a + b, points)
                if foot is not None and place(name, foot):
                    placed = True
                    segments.append(source + name)
        for m in _C_REFLECT_LINE.finditer(text):
            name, source, a, b = m.groups()
            if {source, a, b} <= set(points):
                foot = _foot(points[source], a + b, points)
                if foot is not None:
                    placed |= place(
                        name,
                        tuple(
                            2 * f - s for f, s in zip(foot, points[source], strict=True)
                        ),
                    )
        for m in _C_REFLECT_POINT.finditer(text):
            name, source, center = m.groups()
            if {source, center} <= set(points):
                placed |= place(
                    name,
                    tuple(
                        2 * c - s
                        for c, s in zip(points[center], points[source], strict=True)
                    ),
                )
        for m in _C_CENTROID.finditer(text):
            name, *vertices = m.groups()
            if set(vertices) <= set(points):
                placed |= place(
                    name,
                    tuple(
                        sum(points[v][i] for v in vertices) / 3
                        for i in range(len(points[vertices[0]]))
                    ),
                )
        placed |= _vector_relation(text, points)
        if not placed:
            break

    for m in _C_DRAW_SEGMENTS.finditer(text):
        for pair in re.findall(r"[A-Z]\d?[A-Z]\d?", m.group(1)):
            names = re.findall(r"[A-Z]\d?", pair)
            if len(names) == 2 and set(names) <= set(points):
                segments.append(pair)
    for m in _C_DRAW_POLYGON.finditer(text):
        if set(m.group(1)) <= set(points):
            polygons.append(m.group(1))


def _foot(
    point: Coordinates, target: str, points: dict[str, Coordinates]
) -> Coordinates | None:
    if len(point) == 3 and target in _AXES_3D:
        axis = _AXES_3D[target].index(1)
        return tuple(
            value if index == axis else 0.0 for index, value in enumerate(point)
        )
    if len(point) == 3 and target in _PLANES_3D:
        return tuple(
            0.0 if index == _PLANES_3D[target] else value
            for index, value in enumerate(point)
        )
    if len(point) == 2 and target in ("Ox", "Oy"):
        return (point[0], 0.0) if target == "Ox" else (0.0, point[1])
    if re.fullmatch(r"[A-Z]{2}", target) and {target[0], target[1]} <= set(points):
        a, b = points[target[0]], points[target[1]]
        direction = [q - p for p, q in zip(a, b, strict=True)]
        length = sum(v * v for v in direction)
        if length == 0:
            return None
        t = (
            sum((p - q) * d for p, q, d in zip(point, a, direction, strict=True))
            / length
        )
        return tuple(q + t * d for q, d in zip(a, direction, strict=True))
    return None


def _free_name(name: str, points: dict[str, Coordinates]) -> str | None:
    return next(
        (
            label
            for label in (f"{name}'", f"{name}1", f"{name}2", f"{name}3")
            if label not in points
        ),
        None,
    )


def _sequence_points(clean: str) -> dict[str, Coordinates]:
    """Points ``(n, f(n))`` for the listed values of ``n``."""
    pair, values = _SEQUENCE.search(clean), _SEQUENCE_VALUES.search(clean)
    if not pair or not values:
        return {}
    function = compile_expression(re.sub(r"\bn\b", "x", pair.group(1)))
    if function is None:
        return {}
    found: dict[str, Coordinates] = {}
    for raw in re.split(r"\s*[,;]\s*", values.group(1))[:8]:
        n = int(raw)
        y = function(float(n))
        if y is None or not math.isfinite(y):
            return {}
        found[f"P{n}" if 0 <= n <= 9 else f"P{len(found)}"] = (float(n), round(y, 6))
    return found


def _sketch_triangle(clean: str) -> dict[str, Coordinates]:
    """A triangle named without coordinates, with its named midpoints and centroid."""
    match = _TRIANGLE.search(clean)
    if not match:
        return {}
    vertices = dict(zip(match.groups(), _SKETCH_TRIANGLE, strict=True))
    found: dict[str, Coordinates] = dict(vertices)
    for names, sides in ((m.group(1), m.group(2)) for m in _MIDPOINTS.finditer(clean)):
        for name, side in zip(
            re.findall(r"[A-Z]", names), re.findall(r"[A-Z]{2}", sides), strict=False
        ):
            if {side[0], side[1]} <= set(vertices) and name not in vertices:
                a, b = vertices[side[0]], vertices[side[1]]
                found[name] = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    centroid = _CENTROID.search(clean)
    if centroid:
        found[centroid.group(1)] = (
            sum(v[0] for v in vertices.values()) / 3,
            sum(v[1] for v in vertices.values()) / 3,
        )
    return found


def _space_lines(clean: str) -> list[OxyzLine]:
    """Lines given in vector form or as a parametric system."""
    lines: list[OxyzLine] = []
    for index, match in enumerate(_LINE_VECTOR.finditer(clean)):
        name = re.sub(r"[_{}]", "", match.group(1) or "") or (
            "d" if index == 0 else f"d{index + 1}"
        )
        x0, y0, z0, u, v, w = (_number(match.group(i)) for i in range(2, 8))
        if (u, v, w) != (0, 0, 0):
            lines.append(OxyzLine(name=name, x0=x0, y0=y0, z0=z0, u=u, v=v, w=w))
    if lines:
        return lines
    parts: dict[str, tuple[float, float]] = {}
    for match in _PARAMETRIC.finditer(clean):
        sign = -1.0 if match.group(3) == "-" else 1.0
        slope = sign * (_number(match.group(4)) if match.group(4) else 1.0)
        parts.setdefault(
            match.group(1), (_number(match.group(2)) if match.group(2) else 0.0, slope)
        )
    if len(parts) == 3:
        (x0, u), (y0, v), (z0, w) = parts["x"], parts["y"], parts["z"]
        lines.append(OxyzLine(name="d", x0=x0, y0=y0, z0=z0, u=u, v=v, w=w))
    return lines


def _planes(clean: str) -> list[OxyzPlane]:
    """Planes ``a·x + b·y + c·z + d = 0`` written in the text (named or not)."""
    planes: list[OxyzPlane] = []
    defaults = iter(("P", "Q", "R"))
    for match in _EQUATION.finditer(clean):
        coefficients = _linear(match.group(1))
        if coefficients is None:
            continue
        a, b, c, d = coefficients
        d -= _number(match.group(2))
        if (a, b, c) == (0, 0, 0):
            continue
        label = _PLANE_NAME.search(clean[max(0, match.start() - 12) : match.start()])
        name = (label.group(1) or label.group(2)) if label else next(defaults, "P")
        plane = OxyzPlane(name=name, a=a, b=b, c=c, d=d)
        if plane not in planes:
            planes.append(plane)
    return planes


def _intersection(first: OxyzPlane, second: OxyzPlane) -> OxyzLine | None:
    """The line where two planes meet (None when they are parallel)."""
    n1, n2 = (first.a, first.b, first.c), (second.a, second.b, second.c)
    u = (
        n1[1] * n2[2] - n1[2] * n2[1],
        n1[2] * n2[0] - n1[0] * n2[2],
        n1[0] * n2[1] - n1[1] * n2[0],
    )
    if max(abs(v) for v in u) < 1e-9:
        return None
    # The point of the line closest to the origin solves n1·p = -d1, n2·p = -d2, u·p = 0.
    rows = (n1, n2, u)
    rhs = (-first.d, -second.d, 0.0)
    det = _det(rows)
    point = [_det(_with_column(rows, rhs, k)) / det for k in range(3)]
    return OxyzLine(
        name="d",
        x0=round(point[0], 6),
        y0=round(point[1], 6),
        z0=round(point[2], 6),
        u=u[0],
        v=u[1],
        w=u[2],
    )


def _with_column(
    rows: tuple[tuple[float, float, float], ...],
    column: tuple[float, float, float],
    k: int,
) -> tuple[tuple[float, float, float], ...]:
    """The matrix with column ``k`` replaced (Cramer's rule)."""
    return tuple(
        (
            column[r] if k == 0 else row[0],
            column[r] if k == 1 else row[1],
            column[r] if k == 2 else row[2],
        )
        for r, row in enumerate(rows)
    )


def _det(m: tuple[tuple[float, float, float], ...]) -> float:
    return (
        m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
        - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
        + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0])
    )


def _linear(expression: str) -> tuple[float, float, float, float] | None:
    """Coefficients of x, y, z and the constant of a sum like ``2x - y + 3``."""
    values = {"x": 0.0, "y": 0.0, "z": 0.0, "": 0.0}
    text = expression.replace(" ", "").replace(",", ".")
    for sign, number, variable in re.findall(r"([+-]?)(\d+(?:\.\d+)?)?([xyz]?)", text):
        if not number and not variable:
            continue
        value = float(number) if number else 1.0
        values[variable] += -value if sign == "-" else value
    return values["x"], values["y"], values["z"], values[""]


def parameter_marks(clean: str) -> tuple[int, ...]:
    """Values of t to mark on a line (``đánh dấu t = 0, 1``)."""
    match = _PARAMETER_MARKS.search(clean)
    return (
        tuple(int(v) for v in re.split(r"\s*[,;]\s*", match.group(1))) if match else ()
    )
