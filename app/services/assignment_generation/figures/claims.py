"""Judge one vector or coordinate claim against the solved points of a figure.

A true/false statement or an MCQ choice such as ``vectơ HD = 1/2 vectơ BC``,
``Điểm N có tọa độ là (3;-8)`` or ``\\overrightarrow{HD} \\perp \\overrightarrow{BC}`` is
evaluated exactly on the figure's points. Only a claim that is the whole text (an
optional lead-in such as "Ta có" aside) is judged; a compound claim ("... và ..."), a claim
naming a point the figure does not fix, or anything else unreadable gives None, so a check
built on it can only be skipped, never wrong.
"""

from __future__ import annotations

import math
import re
import unicodedata

Coordinates = tuple[float, ...]

_NUM = r"[+-]?\s*\d+(?:[.,]\d+)?(?:\s*/\s*\d+(?:[.,]\d+)?)?"
_NAME = r"[A-Z]\d?'?"
_LEAD_IN = re.compile(
    r"^(?:(?:ta\s+có|ta\s+được|khi\s+đó|suy\s+ra|do\s+đó|vậy|đẳng\s+thức|hệ\s+thức|mệnh\s+đề)"
    r"\s*[:,]?\s*)*",
    re.IGNORECASE,
)
_TERM = re.compile(
    rf"\s*([+-])?\s*(?:\(?\s*({_NUM})\s*\)?\s*\.?\s*)?vectơ\s+(0|{_NAME}{_NAME})(?![\w'])"
)
_TUPLE = r"\(\s*([^()]*?)\s*\)"
_POINT_COORD = re.compile(
    rf"^(?:tọa\s+độ\s+(?:của\s+)?)?(?:điểm\s+)?({_NAME})\s*"
    rf"(?:có\s+tọa\s+độ\s+(?:là\s+)?|là\s+|=\s*)?{_TUPLE}$",
    re.IGNORECASE,
)
_VECTOR_COORD = re.compile(
    rf"^(?:tọa\s+độ\s+(?:của\s+)?)?vectơ\s+({_NAME})({_NAME})\s*"
    rf"(?:có\s+tọa\s+độ\s+(?:là\s+)?|là\s+|=\s*){_TUPLE}$",
    re.IGNORECASE,
)
_PAIR = rf"(?:vectơ\s+)?({_NAME})({_NAME})"
_PERPENDICULAR = re.compile(
    rf"^{_PAIR}\s*(?:⊥|vuông\s+góc\s+(?:với\s+)?)\s*{_PAIR}$", re.IGNORECASE
)
_COLLINEAR = re.compile(
    rf"^{_PAIR}\s*(?:cùng\s+phương|song\s+song|//|∥)\s*(?:với\s+)?{_PAIR}$",
    re.IGNORECASE,
)
_SAME_DIRECTION = re.compile(
    rf"^{_PAIR}\s*(cùng|ngược)\s+hướng\s*(?:với\s+)?{_PAIR}$", re.IGNORECASE
)
_DOT = re.compile(
    rf"^vectơ\s+({_NAME})({_NAME})\s*(?:\.|·)\s*vectơ\s+({_NAME})({_NAME})\s*=\s*({_NUM})$",
    re.IGNORECASE,
)


def normalize_claim(text: str) -> str:
    """LaTeX vectors, fractions and symbols written as plain words."""
    text = unicodedata.normalize("NFC", text or "")
    text = text.replace("$", " ").replace("\\(", " ").replace("\\)", " ")
    text = re.sub(r"\\(?:left|right)\b", "", text)
    text = re.sub(r"\\[,;!: ]", " ", text)
    text = re.sub(
        r"\\+(?:overrightarrow|vec)\s*\{\s*([A-Z]\d?'?)\s*([A-Z]\d?'?)\s*\}",
        r" vectơ \1\2 ",
        text,
    )
    text = re.sub(r"\\+(?:overrightarrow|vec)\s*\{\s*0\s*\}", " vectơ 0 ", text)
    text = re.sub(
        r"\\+(?:overrightarrow|vec)\s*([A-Z]\d?)([A-Z]\d?)", r" vectơ \1\2 ", text
    )
    text = re.sub(
        r"\\+[dt]?frac\s*\{\s*(\d+(?:[.,]\d+)?)\s*\}\s*\{\s*(\d+(?:[.,]\d+)?)\s*\}",
        r" \1/\2 ",
        text,
    )
    text = re.sub(r"\\+[dt]?frac\s*(\d)(\d)", r" \1/\2 ", text)
    text = text.replace("\\perp", "⊥").replace("\\parallel", "∥").replace("\\cdot", "·")
    text = text.replace("{,}", ".")
    text = re.sub(r"\bvector\b|\bvecto\b|\bvéctơ\b", "vectơ", text, flags=re.IGNORECASE)
    text = re.sub(r"\bvectơ\b", "vectơ", text, flags=re.IGNORECASE)
    text = re.sub(r"vectơ(?:\s+vectơ)+", "vectơ", text)
    text = text.replace("{", " ").replace("}", " ")
    return re.sub(r"\s+", " ", text).strip()


def judge_figure_claim(text: str, points: dict[str, Coordinates] | None) -> bool | None:
    """Whether a single claim holds on the figure's points.

    Args:
        text: A true/false statement or an MCQ choice.
        points: Point name -> exact coordinates of the solved figure.

    Returns:
        True or False when the claim is one readable vector/coordinate claim about fixed
        points; None otherwise.
    """
    if not points:
        return None
    claim = normalize_claim(text)
    claim = re.sub(r"[\s.;]+$", "", claim)
    claim = _LEAD_IN.sub("", claim).strip()
    if not claim or re.search(
        r"\b(?:và|hoặc|đồng\s+thời|nhưng)\b", claim, re.IGNORECASE
    ):
        return None
    for judge in (
        _judge_point,
        _judge_vector_coordinates,
        _judge_relation,
        _judge_dot,
        _judge_equation,
    ):
        verdict = judge(claim, points)
        if verdict is not None:
            return verdict
    return None


def _number(raw: str) -> float | None:
    text = raw.replace(" ", "").replace(",", ".")
    try:
        if "/" in text:
            numerator, denominator = text.split("/", 1)
            return float(numerator) / float(denominator) if float(denominator) else None
        return float(text)
    except ValueError:
        return None


def _tuple(raw: str, size: int) -> tuple[float, ...] | None:
    parts = raw.split(";") if ";" in raw else raw.split(",")
    if len(parts) != size:
        return None
    values = [_number(part) for part in parts]
    if any(value is None for value in values):
        return None
    return tuple(value for value in values if value is not None)


def _vector(points: dict[str, Coordinates], start: str, end: str) -> Coordinates | None:
    if start not in points or end not in points:
        return None
    return tuple(q - p for p, q in zip(points[start], points[end], strict=True))


def _close(first: Coordinates, second: Coordinates) -> bool:
    return len(first) == len(second) and all(
        abs(a - b) <= 1e-6 * max(1.0, abs(b))
        for a, b in zip(first, second, strict=True)
    )


def _cross_zero(u: Coordinates, w: Coordinates) -> bool:
    if len(u) == 2:
        return abs(u[0] * w[1] - u[1] * w[0]) <= 1e-6 * max(
            1.0, math.hypot(*u) * math.hypot(*w)
        )
    cross = (
        u[1] * w[2] - u[2] * w[1],
        u[2] * w[0] - u[0] * w[2],
        u[0] * w[1] - u[1] * w[0],
    )
    return math.hypot(*cross) <= 1e-6 * max(1.0, math.hypot(*u) * math.hypot(*w))


def _dot_product(u: Coordinates, w: Coordinates) -> float:
    return sum(a * b for a, b in zip(u, w, strict=True))


def _judge_point(claim: str, points: dict[str, Coordinates]) -> bool | None:
    match = _POINT_COORD.match(claim)
    if not match or match.group(1) not in points:
        return None
    expected = points[match.group(1)]
    stated = _tuple(match.group(2), len(expected))
    return None if stated is None else _close(stated, expected)


def _judge_vector_coordinates(
    claim: str, points: dict[str, Coordinates]
) -> bool | None:
    match = _VECTOR_COORD.match(claim)
    if not match:
        return None
    vector = _vector(points, match.group(1), match.group(2))
    if vector is None:
        return None
    stated = _tuple(match.group(3), len(vector))
    return None if stated is None else _close(stated, vector)


def _judge_relation(claim: str, points: dict[str, Coordinates]) -> bool | None:
    for pattern, kind in (
        (_PERPENDICULAR, "perp"),
        (_COLLINEAR, "collinear"),
        (_SAME_DIRECTION, "direction"),
    ):
        match = pattern.match(claim)
        if not match:
            continue
        groups = [g for g in match.groups()]
        sense = groups.pop(2) if kind == "direction" else None
        u = _vector(points, groups[0], groups[1])
        w = _vector(points, groups[2], groups[3])
        if u is None or w is None or math.hypot(*u) < 1e-12 or math.hypot(*w) < 1e-12:
            return None
        if kind == "perp":
            return abs(_dot_product(u, w)) <= 1e-6 * max(
                1.0, math.hypot(*u) * math.hypot(*w)
            )
        if kind == "collinear":
            return _cross_zero(u, w)
        dot = _dot_product(u, w)
        return _cross_zero(u, w) and (
            dot > 0 if sense and sense.lower() == "cùng" else dot < 0
        )
    return None


def _judge_dot(claim: str, points: dict[str, Coordinates]) -> bool | None:
    match = _DOT.match(claim)
    if not match:
        return None
    u = _vector(points, match.group(1), match.group(2))
    w = _vector(points, match.group(3), match.group(4))
    stated = _number(match.group(5))
    if u is None or w is None or stated is None:
        return None
    value = _dot_product(u, w)
    return abs(value - stated) <= 1e-6 * max(1.0, abs(stated))


def _combination(side: str, points: dict[str, Coordinates]) -> Coordinates | None:
    """Sum of ``k vectơ PQ`` terms when the whole side is such a sum."""
    position, total, first = 0, None, True
    side = side.strip()
    size = len(next(iter(points.values())))
    while position < len(side):
        term = _TERM.match(side, position)
        if term is None or (not first and term.group(1) is None):
            return None
        sign = -1.0 if term.group(1) == "-" else 1.0
        coefficient = _number(term.group(2)) if term.group(2) else 1.0
        if coefficient is None:
            return None
        name = term.group(3)
        if name == "0":
            vector: Coordinates = (0.0,) * size
        else:
            names = re.findall(r"[A-Z]\d?'?", name)
            if len(names) != 2:
                return None
            found = _vector(points, names[0], names[1])
            if found is None:
                return None
            vector = found
        scaled = tuple(sign * coefficient * value for value in vector)
        total = (
            scaled
            if total is None
            else tuple(a + b for a, b in zip(total, scaled, strict=True))
        )
        position, first = term.end(), False
        if side[position:].strip() == "":
            break
    return total


def _judge_equation(claim: str, points: dict[str, Coordinates]) -> bool | None:
    if claim.count("=") != 1 or "vectơ" not in claim.lower():
        return None
    left, right = claim.split("=")
    first = _combination(left, points)
    second = _combination(right, points)
    if first is None or second is None:
        return None
    return _close(first, second)
