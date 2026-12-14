"""Plane construction template: synthetic geometry figures built step by step.

The figure text is a list of Vietnamese construction sentences in the style of a
textbook ("Cho đường tròn (O; 5 cm)...", "Kẻ các tiếp tuyến AB, AC với (O)...",
"Gọi H là giao điểm của OA và BC."). Every sentence must match one grammar rule;
an unknown sentence makes the whole text UNSUPPORTED, so a figure is never drawn
from a half-understood description. Question sentences ("Chứng minh...",
"Tính...") are skipped.

Each rule is solved numerically in order, like a ruler-and-compass construction.
The result is exact coordinates for every named point, the circles, the segments
to draw, right-angle marks, given angle arcs and given length labels.
"""

from __future__ import annotations

import logging
import math
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field

from .right_triangle import TemplateMatchStatus

logger = logging.getLogger(__name__)

TEMPLATE_ID = "plane_construction_v1"

Vec = tuple[float, float]

# Point names are always upper case, even inside case-insensitive patterns.
_PT = r"(?-i:[A-Z](?:'|\d)?)"
_PTS = rf"(?:{_PT})+"
_NUM = r"\d+(?:[.,]\d+)?"
_UNIT = r"(?:cm|mm|dm|m)(?![a-zà-ỹ])"
_QTY = (
    rf"(?:(?:{_NUM}\s*)?[Ra](?:\s*√\s*\d+)?(?:\s*/\s*\d+)?(?![A-Za-z])"
    rf"|{_NUM}(?:\s*√\s*\d+)?(?:\s*/\s*\d+)?(?:\s*{_UNIT})?)"
)
_ANGLE = rf"(?P<deg>{_NUM})\s*°"
_CIRCLE_REF = rf"(?:đường\s+tròn\s*)?\((?P<circle>{_PT})(?:\s*[;,][^)]*)?\)"
_EPS = 1e-7
_DEFAULT_RADIUS = 3.0

MAX_STATEMENTS = 24
MAX_POINTS = 26


class ConstructionError(ValueError):
    """A sentence was understood but cannot be constructed."""

    def __init__(self, code: str, message: str, sentence: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.sentence = sentence


# --------------------------------------------------------------------------
# Vector helpers
# --------------------------------------------------------------------------


def _sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1])


def _add(a: Vec, b: Vec) -> Vec:
    return (a[0] + b[0], a[1] + b[1])


def _mul(a: Vec, k: float) -> Vec:
    return (a[0] * k, a[1] * k)


def _dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1]


def _cross(a: Vec, b: Vec) -> float:
    return a[0] * b[1] - a[1] * b[0]


def _norm(a: Vec) -> float:
    return math.hypot(a[0], a[1])


def _unit(a: Vec) -> Vec:
    length = _norm(a)
    if length < _EPS:
        raise ConstructionError("DEGENERATE_CONSTRUCTION", "Hai điểm trùng nhau.")
    return (a[0] / length, a[1] / length)


def _rotate(a: Vec, degrees: float) -> Vec:
    t = math.radians(degrees)
    return (
        a[0] * math.cos(t) - a[1] * math.sin(t),
        a[0] * math.sin(t) + a[1] * math.cos(t),
    )


def _polar(center: Vec, radius: float, degrees: float) -> Vec:
    t = math.radians(degrees)
    return (center[0] + radius * math.cos(t), center[1] + radius * math.sin(t))


def _angle_of(v: Vec) -> float:
    return math.degrees(math.atan2(v[1], v[0])) % 360


def _line_intersection(p: Vec, d: Vec, q: Vec, e: Vec) -> Vec:
    denom = _cross(d, e)
    if abs(denom) < 1e-9 * max(1.0, _norm(d) * _norm(e)):
        raise ConstructionError(
            "PARALLEL_LINES", "Hai đường thẳng song song, không có giao điểm."
        )
    t = _cross(_sub(q, p), e) / denom
    return _add(p, _mul(d, t))


def _line_circle(p: Vec, d: Vec, center: Vec, radius: float) -> list[Vec]:
    u = _unit(d)
    f = _sub(p, center)
    b = _dot(f, u)
    c = _dot(f, f) - radius * radius
    disc = b * b - c
    if disc < -1e-9:
        raise ConstructionError(
            "LINE_MISSES_CIRCLE", "Đường thẳng không cắt đường tròn."
        )
    root = math.sqrt(max(disc, 0.0))
    return [_add(p, _mul(u, -b - root)), _add(p, _mul(u, -b + root))]


def _foot(p: Vec, a: Vec, b: Vec) -> Vec:
    d = _sub(b, a)
    t = _dot(_sub(p, a), d) / _dot(d, d)
    return _add(a, _mul(d, t))


def _circumcenter(a: Vec, b: Vec, c: Vec) -> Vec:
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < _EPS:
        raise ConstructionError("DEGENERATE_CONSTRUCTION", "Ba điểm thẳng hàng.")
    ux = (
        (a[0] ** 2 + a[1] ** 2) * (b[1] - c[1])
        + (b[0] ** 2 + b[1] ** 2) * (c[1] - a[1])
        + (c[0] ** 2 + c[1] ** 2) * (a[1] - b[1])
    ) / d
    uy = (
        (a[0] ** 2 + a[1] ** 2) * (c[0] - b[0])
        + (b[0] ** 2 + b[1] ** 2) * (a[0] - c[0])
        + (c[0] ** 2 + c[1] ** 2) * (b[0] - a[0])
    ) / d
    return (ux, uy)


def _between(x: Vec, a: Vec, b: Vec) -> bool:
    ab = _sub(b, a)
    length2 = _dot(ab, ab)
    if length2 < _EPS:
        return False
    t = _dot(_sub(x, a), ab) / length2
    return 1e-6 < t < 1 - 1e-6 and abs(_cross(_sub(x, a), ab)) / math.sqrt(
        length2
    ) < 1e-6 * max(1.0, math.sqrt(length2))


def _fmt(value: float) -> str:
    rounded = round(value, 2)
    if abs(rounded - round(rounded)) < 1e-9:
        return str(int(round(rounded)))
    return f"{rounded:g}"


# --------------------------------------------------------------------------
# Figure state
# --------------------------------------------------------------------------


@dataclass
class Circle:
    """A drawn circle or semicircle."""

    key: str
    center: Vec
    radius: float
    center_name: str | None = None
    upper_half_only: bool = False


@dataclass
class Quantity:
    """A parsed length: drawing value and the label shown on the figure."""

    value: float
    label: str
    numeric: bool
    unit: str


@dataclass
class GivenLength:
    """A length that the figure shows as a label."""

    a: str
    b: str
    label: str
    value: float | None
    unit: str


@dataclass
class GivenAngle:
    """An angle measure that the figure shows with an arc."""

    arm1: str
    vertex: str
    arm2: str
    degrees: float
    target: str


@dataclass
class ConstructionState:
    """Mutable state while running the construction sentences."""

    points: dict[str, Vec] = field(default_factory=dict)
    circles: dict[str, Circle] = field(default_factory=dict)
    pairs: list[tuple[str, str, str]] = field(default_factory=list)
    right_angles: list[tuple[str, str, str]] = field(default_factory=list)
    angles: list[GivenAngle] = field(default_factory=list)
    lengths: list[GivenLength] = field(default_factory=list)
    radius_labels: list[tuple[str, str]] = field(default_factory=list)
    polygons: list[tuple[str, ...]] = field(default_factory=list)
    symbol_scale: dict[str, float] = field(
        default_factory=lambda: {"R": _DEFAULT_RADIUS, "a": _DEFAULT_RADIUS}
    )
    last_circle: str | None = None
    # True once any position or size was chosen by a default instead of given data.
    free: bool = False
    # True once a length is written with the symbol R or a.
    symbolic: bool = False
    # Points and circles whose position depends on a free (default) choice.
    free_points: set[str] = field(default_factory=set)
    free_circles: set[str] = field(default_factory=set)
    step_free: bool = False
    step_tainted: bool = False

    def mark_free(self) -> None:
        """Mark the current step as a free (sketch) choice."""
        self.free = True
        self.step_free = True

    def begin_step(self) -> None:
        """Start a new construction step with clean free/taint flags."""
        self.step_free = False
        self.step_tainted = False

    # -- points -----------------------------------------------------------
    def pt(self, name: str) -> Vec:
        """Position of a defined point; using a free point taints the step."""
        if name not in self.points:
            raise ConstructionError(
                "UNDEFINED_POINT", f"Điểm {name} được dùng trước khi dựng."
            )
        if name in self.free_points:
            self.step_tainted = True
        return self.points[name]

    def define(self, name: str, position: Vec) -> None:
        """Place a point, rejecting a conflicting position for an existing name."""
        if not all(math.isfinite(v) for v in position):
            raise ConstructionError(
                "DEGENERATE_CONSTRUCTION", f"Không dựng được {name}."
            )
        if name in self.points:
            if _norm(_sub(self.points[name], position)) > 1e-5 * max(1.0, self.scale()):
                raise ConstructionError(
                    "CONFLICTING_POINT",
                    f"Điểm {name} được dựng hai lần ở hai vị trí khác nhau.",
                )
            return
        for other, where in self.points.items():
            if _norm(_sub(where, position)) < 1e-4 * max(1.0, self.scale()):
                raise ConstructionError(
                    "COINCIDENT_POINTS", f"Điểm {name} trùng với điểm {other}."
                )
        if len(self.points) >= MAX_POINTS:
            raise ConstructionError("TOO_MANY_POINTS", "Hình có quá nhiều điểm.")
        self.points[name] = position
        if self.step_free or self.step_tainted:
            self.free_points.add(name)

    def scale(self) -> float:
        """Typical figure size, used for tolerances and default lengths."""
        if not self.points and not self.circles:
            return 1.0
        xs = [p[0] for p in self.points.values()]
        ys = [p[1] for p in self.points.values()]
        for c in self.circles.values():
            xs += [c.center[0] - c.radius, c.center[0] + c.radius]
            ys += [c.center[1] - c.radius, c.center[1] + c.radius]
        return max(max(xs) - min(xs), max(ys) - min(ys), 1.0)

    # -- circles ----------------------------------------------------------
    def circle(self, name: str | None) -> Circle:
        """Look up a circle by its centre name, or the last circle drawn."""
        key = name or self.last_circle
        if key is None or key not in self.circles:
            raise ConstructionError(
                "UNDEFINED_CIRCLE", f"Đường tròn ({name or '?'}) chưa được dựng."
            )
        if key in self.free_circles:
            self.step_tainted = True
        return self.circles[key]

    def add_circle(self, circle: Circle) -> None:
        """Register a circle and make it the current one."""
        if circle.radius <= _EPS:
            raise ConstructionError("DEGENERATE_CONSTRUCTION", "Bán kính phải dương.")
        self.circles[circle.key] = circle
        self.last_circle = circle.key
        if self.step_free or self.step_tainted:
            self.free_circles.add(circle.key)

    def on_circle(self, name: str, circle: Circle) -> bool:
        """Whether a defined point lies on the circle."""
        point = self.points.get(name)
        return point is not None and abs(
            _norm(_sub(point, circle.center)) - circle.radius
        ) < 1e-6 * max(1.0, circle.radius)

    # -- drawing requests -------------------------------------------------
    def seg(self, a: str, b: str, style: str = "solid") -> None:
        """Request a segment to be drawn between two points."""
        if (
            a != b
            and (a, b, style) not in self.pairs
            and (b, a, style) not in self.pairs
        ):
            self.pairs.append((a, b, style))

    def right(self, vertex: str, a: str, b: str) -> None:
        """Mark a right angle at vertex between the two arms."""
        if (vertex, a, b) not in self.right_angles and (
            vertex,
            b,
            a,
        ) not in self.right_angles:
            self.right_angles.append((vertex, a, b))

    def quantity(self, raw: str) -> Quantity:
        """Parse a length such as '5 cm', '2R', 'R√3' or 'R/2'."""
        text = raw.replace(" ", "").replace(",", ".")
        match = re.fullmatch(
            r"(\d+(?:\.\d+)?)?([Ra])?(?:√(\d+))?(?:/(\d+))?(cm|mm|dm|m)?", text
        )
        if not match or (match.group(1) is None and match.group(2) is None):
            raise ConstructionError(
                "INVALID_GIVEN_QUANTITY", f"Không đọc được độ dài '{raw}'."
            )
        coef = float(match.group(1)) if match.group(1) else 1.0
        symbol = match.group(2)
        if symbol:
            self.symbolic = True
        value = coef * (self.symbol_scale[symbol] if symbol else 1.0)
        if match.group(3):
            value *= math.sqrt(float(match.group(3)))
        if match.group(4):
            value /= float(match.group(4))
        if value <= 0 or not math.isfinite(value):
            raise ConstructionError(
                "INVALID_GIVEN_QUANTITY", f"Độ dài '{raw}' không hợp lệ."
            )
        label = re.sub(r"\s+", " ", raw.strip())
        label = re.sub(r"\s*√\s*", "√", label)
        return Quantity(value, label, symbol is None, (match.group(5) or ""))

    def show_length(self, a: str, b: str, qty: Quantity) -> None:
        """Record a given length label for segment ab."""
        if any({g.a, g.b} == {a, b} for g in self.lengths):
            return
        self.lengths.append(
            GivenLength(a, b, qty.label, qty.value if qty.numeric else None, qty.unit)
        )

    def show_angle(
        self, arm1: str, vertex: str, arm2: str, degrees: float, target: str
    ) -> None:
        """Record a given angle arc and its label."""
        if any(g.target == target for g in self.angles):
            return
        self.angles.append(GivenAngle(arm1, vertex, arm2, degrees, target))


# --------------------------------------------------------------------------
# Text normalization and sentence splitting
# --------------------------------------------------------------------------


_SKIP_SENTENCE = re.compile(
    r"^(?:[a-e1-9][).]\s*)?(?:chứng\s+minh|tính|tìm|hỏi|so\s+sánh|khi\s+đó|hãy|chọn|"
    r"khẳng\s+định|mệnh\s+đề|phát\s+biểu|xét\s+tính|giải|cho\s+biết\s+(?:số|độ)|"
    r"học\s+sinh|quan\s+sát|dựa\s+vào|vẽ\s+hình\s*$|vẽ\s+hình\s+minh\s+h[oọ]a)",
    re.IGNORECASE,
)


def normalize_construction_text(text: str) -> str:
    """Map LaTeX and symbol spellings onto the plain construction grammar."""
    s = unicodedata.normalize("NFC", text)
    s = s.replace("$", " ").replace("’", "'").replace("′", "'")
    s = re.sub(r"\\(?:left|right)\s*", "", s)
    s = re.sub(r"\\(?:widehat|hat|angle)\s*\{\s*([A-Z'0-9 ]+)\s*\}", r"góc \1", s)
    s = re.sub(r"\\(?:widehat|hat|angle)\s*([A-Z])", r"góc \1", s)
    s = re.sub(r"∠\s*", "góc ", s)
    s = re.sub(r"\^\s*\{?\s*\\circ\s*\}?|\^\s*\{?\s*o\s*\}?(?![a-z])", "°", s)
    s = re.sub(r"(\d)\s*(?:độ)\b", r"\1°", s)
    s = re.sub(r"\\sqrt\s*\{\s*(\d+)\s*\}", r"√\1", s)
    s = re.sub(r"\\sqrt\s*(\d)", r"√\1", s)
    s = re.sub(r"\\dfrac|\\frac", "", s)
    s = re.sub(r"\\perp|⊥", " vuông góc với ", s)
    s = re.sub(r"\\parallel|//|∥", " song song với ", s)
    s = re.sub(r"\\in(?![a-z])|∈", " thuộc ", s)
    s = re.sub(r"\\cap|∩", " giao ", s)
    s = re.sub(r"\\,|\\;|\\!|\\ ", " ", s)
    # "Cho (O; 5 cm)" is short for "Cho đường tròn (O; 5 cm)".
    s = re.sub(r"(?i)\b(cho|và|vẽ)\s+\((?=(?-i:[A-Z])\s*[;,)])", r"\1 đường tròn (", s)
    # "Kẻ phân giác AD" / "trung tuyến AM" name the segment like "đường phân giác AD".
    s = re.sub(
        r"(?i)(?<!đường )(?<!tia )\b(phân\s+giác|trung\s+tuyến)\s+(?=(?-i:[A-Z][A-Z])\b)",
        r"đường \1 ",
        s,
    )
    s = s.replace("\\", "")
    s = re.sub(r"[ \t]+", " ", s)
    return s.strip()


_CLAUSE_BREAK = re.compile(
    r"(?:,|;)\s*(?=(?:gọi|kẻ|vẽ|lấy|qua|nối|trên|từ|đường\s+thẳng|tiếp\s+tuyến|tia|"
    r"các\s+đường|hai\s+đường|đường\s+cao|đường\s+tròn)\b)"
    r"|\s+và\s+(?=(?:gọi|kẻ|vẽ|lấy|nối)\b)"
    r"|(?:,|\s+và)\s+(?=(?:một\s+)?(?:điểm|dây(?:\s+cung)?)\s+[A-Z])",
    re.IGNORECASE,
)


def split_construction_sentences(text: str) -> list[str]:
    """Split construction text into clauses, outside parentheses only."""
    normalized = normalize_construction_text(text)
    pieces: list[str] = []
    depth = 0
    current: list[str] = []
    for index, ch in enumerate(normalized):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        nxt = normalized[index + 1] if index + 1 < len(normalized) else " "
        prev = normalized[index - 1] if index > 0 else " "
        is_stop = (
            ch in ".!?\n"
            and depth == 0
            and not (ch == "." and prev.isdigit() and nxt.isdigit())
        )
        if is_stop:
            pieces.append("".join(current))
            current = []
            continue
        current.append(ch)
    pieces.append("".join(current))

    clauses: list[str] = []
    for piece in pieces:
        piece = piece.strip(" ,;:")
        if not piece:
            continue
        for clause in _split_outside_parens(piece):
            clause = clause.strip(" ,;:")
            if clause:
                clauses.append(clause)
    return clauses


def _split_outside_parens(text: str) -> list[str]:
    masked = re.sub(r"\([^()]*\)", lambda m: "\0" * len(m.group(0)), text)
    cuts = [0]
    for match in _CLAUSE_BREAK.finditer(masked):
        cuts.append(match.start())
        cuts.append(match.end())
    cuts.append(len(text))
    return [text[cuts[i] : cuts[i + 1]] for i in range(0, len(cuts) - 1, 2)]


def _names(text: str) -> list[str]:
    return re.findall(_PT, text)


def _two(token: str) -> tuple[str, str]:
    names = _names(token.strip())
    if len(names) != 2 or "".join(names) != re.sub(r"\s+", "", token.strip()):
        raise ConstructionError(
            "INVALID_GEOMETRY_SPECIFICATION", f"'{token}' không phải tên đoạn thẳng."
        )
    return names[0], names[1]


def _three(token: str) -> tuple[str, str, str]:
    names = _names(token.strip())
    if len(names) != 3:
        raise ConstructionError(
            "INVALID_GEOMETRY_SPECIFICATION", f"'{token}' không phải tên tam giác."
        )
    return names[0], names[1], names[2]


def _list_items(text: str) -> list[str]:
    return [item.strip() for item in re.split(r",|\bvà\b", text) if item.strip()]


# --------------------------------------------------------------------------
# Targets: a line through a point meets lines or circles
# --------------------------------------------------------------------------


@dataclass
class _Target:
    kind: str  # "line" | "circle"
    a: str = ""
    b: str = ""
    circle: str | None = None


def _parse_target(state: ConstructionState, text: str) -> _Target:
    raw = text.strip()
    raw = re.sub(
        r"^(?:lần\s+lượt\s+)?(?:các\s+)?(?:đường\s+thẳng|cạnh|đoạn(?:\s+thẳng)?|tia|dây(?:\s+cung)?)\s+",
        "",
        raw,
        flags=re.IGNORECASE,
    )
    circle = re.fullmatch(
        rf"(?:nửa\s+)?(?:đường\s+tròn\s*)?(?:\(({_PT})(?:\s*[;,][^)]*)?\))?",
        raw,
        re.IGNORECASE,
    )
    if circle and (circle.group(1) or re.search(r"đường\s+tròn", raw, re.IGNORECASE)):
        return _Target("circle", circle=circle.group(1))
    a, b = _two(raw)
    return _Target("line", a=a, b=b)


def _hints(sentence: str) -> tuple[list[tuple[str, str, str]], list[str]]:
    between = [
        (m.group(1), m.group(2), m.group(3))
        for m in re.finditer(
            rf"({_PT})\s+nằm\s+giữa\s+({_PT})\s+và\s+({_PT})", sentence, re.IGNORECASE
        )
    ]
    excluded = [
        m.group(2)
        for m in re.finditer(rf"({_PT})\s+khác\s+({_PT})", sentence, re.IGNORECASE)
    ]
    return between, excluded


def _meet_targets(
    state: ConstructionState,
    origin_name: str | None,
    origin: Vec,
    direction: Vec,
    targets_text: str,
    names_text: str,
    sentence: str,
    *,
    ray: bool = False,
) -> list[str]:
    """Intersect a line through origin with each target and define the new names."""
    targets = [_parse_target(state, item) for item in _list_items(targets_text)]
    names = _names(names_text)
    between, excluded = _hints(sentence)
    created: list[str] = []
    if len(targets) == 1 and targets[0].kind == "circle" and len(names) in (1, 2):
        circle = state.circle(targets[0].circle)
        hits = _line_circle(origin, direction, circle.center, circle.radius)
        if ray:
            hits = [h for h in hits if _dot(_sub(h, origin), direction) > 1e-9]
        known = [
            n
            for n, p in state.points.items()
            if any(_norm(_sub(p, h)) < 1e-6 * max(1.0, circle.radius) for h in hits)
        ]
        fresh = [
            h
            for h in hits
            if not any(
                _norm(_sub(state.points[n], h)) < 1e-6 * max(1.0, circle.radius)
                for n in known
            )
            and not any(
                _norm(_sub(state.points[n], h)) < 1e-6 * max(1.0, circle.radius)
                for n in excluded
                if n in state.points
            )
        ]
        wanted = [n for n in names if n not in state.points]
        if len(fresh) < len(wanted):
            raise ConstructionError(
                "LINE_MISSES_CIRCLE",
                f"Đường thẳng không cắt ({circle.key}) tại đủ điểm mới cho {', '.join(wanted)}.",
            )
        inside = _norm(_sub(origin, circle.center)) < circle.radius - 1e-9
        if inside or (origin_name is not None and state.on_circle(origin_name, circle)):
            fresh.sort(key=lambda h: (-round(h[1], 6), h[0]))
        else:
            fresh.sort(key=lambda h: _norm(_sub(h, origin)))
        for name, hit in zip(wanted, fresh, strict=False):
            state.define(name, hit)
            created.append(name)
        if len(wanted) == 2:
            for x, y, z in between:
                if {x, z} == set(wanted) or {x, y} == set(wanted) or x in wanted:
                    if all(n in state.points for n in (x, y, z)) and not _between(
                        state.points[x], state.points[y], state.points[z]
                    ):
                        p, q = wanted
                        state.points[p], state.points[q] = (
                            state.points[q],
                            state.points[p],
                        )
                        break
        return created
    if len(targets) != len(names):
        raise ConstructionError(
            "PROBLEM_EXTRACTION_AMBIGUOUS",
            "Số đối tượng bị cắt không khớp số giao điểm được đặt tên.",
        )
    for target, name in zip(targets, names, strict=True):
        if target.kind == "line":
            pa, pb = state.pt(target.a), state.pt(target.b)
            hit = _line_intersection(origin, direction, pa, _sub(pb, pa))
            state.define(name, hit)
            state.seg(target.a, target.b)
            state.seg(target.a, name)
            state.seg(target.b, name)
        else:
            circle = state.circle(target.circle)
            hits = _line_circle(origin, direction, circle.center, circle.radius)
            hits = [
                h
                for h in hits
                if not any(
                    _norm(_sub(p, h)) < 1e-6 * max(1.0, circle.radius)
                    for p in state.points.values()
                )
            ] or hits
            hits.sort(key=lambda h: _norm(_sub(h, origin)))
            state.define(name, hits[0])
        created.append(name)
    return created


# --------------------------------------------------------------------------
# Base shapes
# --------------------------------------------------------------------------


def _solve_triangle(
    sides: dict[frozenset[str], float],
    angles: dict[str, float],
    names: tuple[str, str, str],
    kind: set[str],
    apex: str | None,
    notes: list[str] | None = None,
) -> tuple[float, float, float, float, float, float]:
    """Return side lengths (a, b, c) opposite (X, Y, Z) and angles (X, Y, Z).

    ``notes`` receives "default" whenever a default shape or size was used.
    """
    notes = notes if notes is not None else []
    x, y, z = names
    opp = {x: frozenset((y, z)), y: frozenset((x, z)), z: frozenset((x, y))}
    ang = dict(angles)
    if "đều" in kind:
        for v in names:
            ang.setdefault(v, 60.0)
    if apex is not None and "vuông" in kind:
        ang[apex] = 90.0
    if apex is not None and "cân" in kind:
        others = [v for v in names if v != apex]
        if "vuông" in kind:
            ang.setdefault(others[0], 45.0)
            ang.setdefault(others[1], 45.0)
        if others[0] in ang and others[1] not in ang:
            ang[others[1]] = ang[others[0]]
        elif others[1] in ang and others[0] not in ang:
            ang[others[0]] = ang[others[1]]
        elif apex in ang and others[0] not in ang:
            ang[others[0]] = ang[others[1]] = (180 - ang[apex]) / 2
        leg1, leg2 = frozenset((apex, others[0])), frozenset((apex, others[1]))
        if leg1 in sides and leg2 not in sides:
            sides[leg2] = sides[leg1]
        elif leg2 in sides and leg1 not in sides:
            sides[leg1] = sides[leg2]
    if len(ang) == 2:
        missing = next(v for v in names if v not in ang)
        ang[missing] = 180 - sum(ang.values())
    if any(v <= 0 or v >= 180 for v in ang.values()) or (
        len(ang) == 3 and abs(sum(ang.values()) - 180) > 1e-6
    ):
        raise ConstructionError(
            "INVALID_GIVEN_QUANTITY", "Tổng các góc của tam giác không bằng 180°."
        )

    side: dict[str, float | None] = {v: sides.get(opp[v]) for v in names}
    known_sides = [v for v in names if side[v] is not None]

    def length(v: str) -> float:
        value = side[v]
        if value is None:
            raise ConstructionError(
                "INVALID_GIVEN_QUANTITY", "Thiếu dữ kiện cạnh của tam giác."
            )
        return value

    def law_of_sines(scale_vertex: str) -> None:
        k = length(scale_vertex) / math.sin(math.radians(ang[scale_vertex]))
        for v in names:
            computed = k * math.sin(math.radians(ang[v]))
            if (given := side[v]) is not None and abs(given - computed) > 1e-3 * max(
                1.0, computed
            ):
                raise ConstructionError(
                    "INVALID_GIVEN_QUANTITY", "Dữ kiện tam giác mâu thuẫn."
                )
            side[v] = computed

    if len(known_sides) == 3:
        a, b, c = (length(v) for v in names)
        if a + b <= c or a + c <= b or b + c <= a:
            raise ConstructionError(
                "INVALID_GIVEN_QUANTITY", "Ba cạnh không lập thành tam giác."
            )
        computed = {
            x: math.degrees(math.acos((b * b + c * c - a * a) / (2 * b * c))),
            y: math.degrees(math.acos((a * a + c * c - b * b) / (2 * a * c))),
        }
        computed[z] = 180 - computed[x] - computed[y]
        for v, value in computed.items():
            if v in ang and abs(ang[v] - value) > 0.05:
                raise ConstructionError(
                    "INVALID_GIVEN_QUANTITY", "Dữ kiện tam giác mâu thuẫn."
                )
        ang = computed
    elif len(known_sides) == 2:
        missing = next(v for v in names if side[v] is None)
        p, q = known_sides
        if missing in ang:
            side[missing] = math.sqrt(
                length(p) ** 2
                + length(q) ** 2
                - 2 * length(p) * length(q) * math.cos(math.radians(ang[missing]))
            )
            return _solve_triangle(
                {opp[v]: length(v) for v in names},
                dict(angles),
                names,
                kind,
                apex,
                notes,
            )
        if p in ang or q in ang:
            known_v, other_v = (p, q) if p in ang else (q, p)
            ratio = (
                length(other_v) * math.sin(math.radians(ang[known_v])) / length(known_v)
            )
            if ratio > 1 + 1e-9:
                raise ConstructionError(
                    "INVALID_GIVEN_QUANTITY",
                    "Không tồn tại tam giác với dữ kiện đã cho.",
                )
            ang[other_v] = math.degrees(math.asin(min(1.0, ratio)))
            ang[missing] = 180 - ang[known_v] - ang[other_v]
            if ang[missing] <= 0:
                raise ConstructionError(
                    "INVALID_GIVEN_QUANTITY",
                    "Không tồn tại tam giác với dữ kiện đã cho.",
                )
            law_of_sines(known_v)
        else:
            # Two sides without an angle: use the default shape for the free angle.
            default_angle = _default_angles(names, kind, apex, ang)[missing]
            notes.append("default")
            ang_given = dict(angles)
            ang_given[missing] = default_angle
            return _solve_triangle(
                {opp[v]: length(v) for v in known_sides},
                ang_given,
                names,
                kind - {"đều"},
                apex,
                notes,
            )
    if len(ang) < 3:
        ang = _default_angles(names, kind, apex, ang)
        notes.append("default")
    if all(side[v] is None for v in names):
        notes.append("default")
        k = _DEFAULT_RADIUS * 2.0
        for v in names:
            side[v] = k * math.sin(math.radians(ang[v]))
    elif any(side[v] is None for v in names) or len(known_sides) < 3:
        anchor = next(v for v in names if side[v] is not None)
        law_of_sines(anchor)
    return (length(x), length(y), length(z), ang[x], ang[y], ang[z])


def _default_angles(
    names: tuple[str, str, str],
    kind: set[str],
    apex: str | None,
    known: dict[str, float],
) -> dict[str, float]:
    x, y, z = names
    if "đều" in kind:
        base = {x: 60.0, y: 60.0, z: 60.0}
    elif "vuông" in kind and apex is not None and "cân" in kind:
        base = {v: (90.0 if v == apex else 45.0) for v in names}
    elif "vuông" in kind and apex is not None:
        others = [v for v in names if v != apex]
        base = {apex: 90.0, others[0]: 53.13, others[1]: 36.87}
    elif "cân" in kind and apex is not None:
        base = {v: (44.0 if v == apex else 68.0) for v in names}
    elif "tù" in kind:
        base = {x: 112.0, y: 40.0, z: 28.0}
    else:
        base = {x: 64.0, y: 68.0, z: 48.0}
    if not known:
        return base
    result = dict(known)
    free = [v for v in names if v not in result]
    remaining = 180 - sum(result.values())
    weight = sum(base[v] for v in free)
    for v in free:
        result[v] = remaining * base[v] / weight
    return result


_TRIANGLE = re.compile(
    rf"^(?:cho\s+)?tam\s+giác\s+(?:(?P<adj>nhọn|tù|đều|thường|bất\s+k[ìỳ])\s+)?(?P<n>{_PT}{_PT}{_PT})\b(?P<rest>.*)$",
    re.IGNORECASE,
)


def _triangle(state: ConstructionState, sentence: str) -> bool:
    match = _TRIANGLE.match(sentence)
    if not match:
        return False
    names = _three(match.group("n"))
    rest = match.group("rest")
    if match.group("adj") and not re.match(
        r"\s*(?:bất|thường)", match.group("adj"), re.IGNORECASE
    ):
        # "tam giác nhọn ABC" says the same as "tam giác ABC nhọn".
        rest = f" {match.group('adj')}{rest}"
    kind: set[str] = set()
    apex: str | None = None
    if m := re.search(rf"vuông\s+cân\s+tại\s+({_PT})", rest, re.IGNORECASE):
        kind |= {"vuông", "cân"}
        apex = m.group(1)
    elif m := re.search(rf"vuông\s+(?:tại|ở)\s+({_PT})", rest, re.IGNORECASE):
        kind.add("vuông")
        apex = m.group(1)
    elif m := re.search(rf"cân\s+(?:tại|ở)\s+({_PT})", rest, re.IGNORECASE):
        kind.add("cân")
        apex = m.group(1)
    if re.search(r"\bđều\b", rest, re.IGNORECASE):
        kind.add("đều")
    if re.search(r"\btù\b", rest, re.IGNORECASE):
        kind.add("tù")
    if apex is not None and apex not in names:
        raise ConstructionError(
            "INVALID_GEOMETRY_SPECIFICATION", f"Đỉnh {apex} không thuộc tam giác."
        )

    sides: dict[frozenset[str], float] = {}
    shown: list[tuple[str, str, Quantity]] = []
    circum = re.search(
        rf"nội\s+tiếp\s+(?:trong\s+)?(?:đường\s+tròn\s*)?\(({_PT})(?:\s*[;,]\s*(?:R\s*=\s*)?({_QTY}))?\)",
        rest,
        re.IGNORECASE,
    )
    rest_wo_circle = rest[: circum.start()] + rest[circum.end() :] if circum else rest
    if circum and circum.group(2):
        radius_q = state.quantity(circum.group(2))
        if radius_q.numeric:
            state.symbol_scale["R"] = radius_q.value
    for m in re.finditer(
        rf"({_PT}{_PT})\s*=\s*({_PT}{_PT})\s*=\s*({_QTY})", rest_wo_circle
    ):
        q = state.quantity(m.group(3))
        for token in (m.group(1), m.group(2)):
            sides[frozenset(_two(token))] = q.value
            shown.append((*_two(token), q))
        common = set(_two(m.group(1))) & set(_two(m.group(2)))
        if len(common) == 1 and apex is None:
            apex = common.pop()
            kind.add("cân")
    for m in re.finditer(rf"(?<![A-Z=]\s)({_PT}{_PT})\s*=\s*({_QTY})", rest_wo_circle):
        end1, end2 = _two(m.group(1))
        if not {end1, end2} <= set(names):
            raise ConstructionError(
                "INVALID_GEOMETRY_SPECIFICATION",
                f"Cạnh {end1}{end2} không thuộc tam giác.",
            )
        q = state.quantity(m.group(2))
        sides.setdefault(frozenset((end1, end2)), q.value)
        if not any({s[0], s[1]} == {end1, end2} for s in shown):
            shown.append((end1, end2, q))
    if m := re.search(rf"({_PT}{_PT})\s*=\s*({_PT}{_PT})(?!\s*=)", rest_wo_circle):
        pair1, pair2 = _two(m.group(1)), _two(m.group(2))
        common = set(pair1) & set(pair2)
        if len(common) == 1 and apex is None:
            apex = common.pop()
            kind.add("cân")
    if "đều" in kind:
        if m := re.search(
            rf"cạnh\s+(?:bằng\s+)?({_QTY})", rest_wo_circle, re.IGNORECASE
        ):
            q = state.quantity(m.group(1))
            for i in range(3):
                sides[frozenset((names[i], names[(i + 1) % 3]))] = q.value
            shown.append((names[1], names[2], q))
    angles: dict[str, float] = {}
    angle_marks: list[tuple[str, float]] = []
    for m in re.finditer(
        rf"góc\s+({_PTS})\s*=\s*{_ANGLE}", rest_wo_circle, re.IGNORECASE
    ):
        parts = _names(m.group(1))
        vertex = parts[1] if len(parts) == 3 else parts[0]
        if vertex not in names:
            raise ConstructionError(
                "INVALID_GEOMETRY_SPECIFICATION",
                f"Góc {m.group(1)} không thuộc tam giác.",
            )
        value = float(m.group("deg").replace(",", "."))
        angles[vertex] = value
        angle_marks.append((m.group(1), value))
    if apex is not None and "vuông" in kind:
        angles[apex] = 90.0

    notes: list[str] = []
    a, b, c, ax, ay, az = _solve_triangle(sides, angles, names, kind, apex, notes)
    if notes:
        state.mark_free()
    x, y, z = names
    pos_y = (0.0, 0.0)
    pos_z = (a, 0.0)
    pos_x = (c * math.cos(math.radians(ay)), c * math.sin(math.radians(ay)))
    if circum:
        center = _circumcenter(pos_x, pos_y, pos_z)
        radius = _norm(_sub(pos_x, center))
        if circum.group(2) and not sides:
            target_radius = state.symbol_scale["R"]
            k = target_radius / radius
            pos_x, pos_y, pos_z, center = (
                _mul(p, k) for p in (pos_x, pos_y, pos_z, center)
            )
            radius = target_radius
        for name, pos in ((x, pos_x), (y, pos_y), (z, pos_z)):
            state.define(name, pos)
        name = circum.group(1)
        state.define(name, center)
        state.add_circle(Circle(name, center, radius, name))
        if circum.group(2):
            q = state.quantity(circum.group(2))
            if q.numeric:
                state.radius_labels.append((name, f"R = {q.label}"))
    else:
        for name, pos in ((x, pos_x), (y, pos_y), (z, pos_z)):
            state.define(name, pos)
    state.seg(x, y)
    state.seg(y, z)
    state.seg(z, x)
    state.polygons.append(names)
    if apex is not None and "vuông" in kind:
        others = [v for v in names if v != apex]
        state.right(apex, others[0], others[1])
    for end1, end2, qty in shown:
        state.show_length(end1, end2, qty)
    for target, value in angle_marks:
        parts = _names(target)
        vertex = parts[1] if len(parts) == 3 else parts[0]
        others = [v for v in names if v != vertex]
        arm1, arm2 = (parts[0], parts[2]) if len(parts) == 3 else (others[0], others[1])
        state.show_angle(arm1, vertex, arm2, value, target)
    return True


_QUAD = re.compile(
    rf"^(?:cho\s+)?(?P<kind>hình\s+vuông|hình\s+chữ\s+nhật|hình\s+bình\s+hành|hình\s+thoi|"
    rf"hình\s+thang(?:\s+vuông|\s+cân)?|tứ\s+giác(?:\s+lồi)?)\s+(?P<n>{_PT}{_PT}{_PT}{_PT})\b(?P<rest>.*)$",
    re.IGNORECASE,
)


def _quadrilateral(state: ConstructionState, sentence: str) -> bool:
    match = _QUAD.match(sentence)
    if not match:
        return False
    kind = re.sub(r"\s+", " ", match.group("kind").lower())
    names = tuple(_names(match.group("n")))
    if len(names) != 4:
        return False
    rest = match.group("rest")
    lengths: dict[frozenset[str], Quantity] = {}
    shown: list[tuple[str, str, Quantity]] = []
    for found in re.finditer(rf"({_PT}{_PT})\s*=\s*({_QTY})", rest):
        a, b = _two(found.group(1))
        q = state.quantity(found.group(2))
        lengths[frozenset((a, b))] = q
        shown.append((a, b, q))
    side_q = None
    if m := re.search(rf"cạnh\s+(?:bằng\s+)?({_QTY})", rest, re.IGNORECASE):
        side_q = state.quantity(m.group(1))
    angle_a = None
    angle_mark = None
    if m := re.search(rf"góc\s+({_PTS})\s*=\s*{_ANGLE}", rest, re.IGNORECASE):
        angle_a = float(m.group("deg").replace(",", "."))
        angle_mark = m.group(1)
    a, b, c, d = names

    def get(p: str, q: str, default: float) -> float:
        item = lengths.get(frozenset((p, q)))
        if item is None:
            state.mark_free()
        return item.value if item else default

    circum = re.search(
        rf"nội\s+tiếp\s+(?:đường\s+tròn\s*)?\(({_PT})(?:\s*[;,]\s*(?:R\s*=\s*)?({_QTY}))?\)",
        rest,
        re.IGNORECASE,
    )
    if kind.startswith("hình vuông"):
        s = side_q.value if side_q else get(a, b, 4.0)
        pts = [(0, 0), (s, 0), (s, s), (0, s)]
        if side_q:
            shown.append((a, b, side_q))
    elif kind.startswith("hình chữ nhật"):
        w = get(a, b, 6.0)
        h = get(b, c, 4.0) if frozenset((b, c)) in lengths else get(a, d, 4.0)
        pts = [(0, 0), (w, 0), (w, h), (0, h)]
    elif kind.startswith("hình bình hành") or kind.startswith("hình thoi"):
        side_len = side_q.value if side_q else None
        w = side_len or get(a, b, 6.0)
        if side_len is not None or kind.startswith("hình thoi"):
            h = w
        elif frozenset((a, d)) in lengths:
            h = get(a, d, 4.0)
        else:
            h = get(b, c, 4.0)
        if angle_a is None:
            state.mark_free()
        t = math.radians(angle_a or 65.0)
        pts = [
            (0, 0),
            (w, 0),
            (w + h * math.cos(t), h * math.sin(t)),
            (h * math.cos(t), h * math.sin(t)),
        ]
        if side_q:
            shown.append((a, b, side_q))
    elif kind.startswith("hình thang"):
        bottom = get(a, b, 7.0)
        top = get(c, d, bottom * 0.55)
        height = 3.6
        leg_q = None
        if m := re.search(rf"cạnh\s+bên\s+(?:bằng\s+)?({_QTY})", rest, re.IGNORECASE):
            leg_q = state.quantity(m.group(1))
            lengths.setdefault(frozenset((a, d)), leg_q)
            shown.append((a, d, leg_q))
        if m := re.search(
            rf"(?:chiều|đường)\s+cao\s+(?:bằng\s+)?({_QTY})", rest, re.IGNORECASE
        ):
            height = state.quantity(m.group(1)).value
        elif "vuông" not in kind and not (
            "cân" in kind
            and (frozenset((a, d)) in lengths or frozenset((b, c)) in lengths)
        ):
            state.mark_free()
        if "vuông" in kind:
            leg = get(a, d, height)
            pts = [(0, 0), (bottom, 0), (top, leg), (0, leg)]
        elif "cân" in kind:
            off = (bottom - top) / 2
            leg_qty = lengths.get(frozenset((a, d))) or lengths.get(frozenset((b, c)))
            if leg_qty is not None:
                if leg_qty.value <= abs(off):
                    raise ConstructionError(
                        "INVALID_GIVEN_QUANTITY", "Cạnh bên quá ngắn."
                    )
                height = math.sqrt(leg_qty.value**2 - off**2)
            pts = [(0, 0), (bottom, 0), (bottom - off, height), (off, height)]
        else:
            state.mark_free()
            pts = [
                (0, 0),
                (bottom, 0),
                (bottom * 0.78, height),
                (bottom * 0.78 - top, height),
            ]
    else:  # tứ giác
        state.mark_free()
        if circum:
            radius = _DEFAULT_RADIUS
            if circum.group(2):
                q = state.quantity(circum.group(2))
                radius = q.value
                if q.numeric:
                    state.symbol_scale["R"] = q.value
            pts = [_polar((0, 0), radius, t) for t in (208, 328, 32, 118)]
        else:
            pts = [(0, 0), (6.2, -0.4), (5.0, 4.1), (1.1, 3.3)]
    for name, pos in zip(names, pts, strict=True):
        state.define(name, (float(pos[0]), float(pos[1])))
    for i in range(4):
        state.seg(names[i], names[(i + 1) % 4])
    state.polygons.append(names)
    if circum:
        center = (
            (0.0, 0.0)
            if kind.startswith("tứ giác")
            else _circumcenter(*(state.pt(n) for n in names[:3]))
        )
        radius = _norm(_sub(state.pt(a), center))
        state.define(circum.group(1), center)
        state.add_circle(Circle(circum.group(1), center, radius, circum.group(1)))
    if "vuông" in kind and kind.startswith("hình thang"):
        state.right(a, b, d)
        state.right(d, a, c)
    for end1, end2, qty in shown:
        state.show_length(end1, end2, qty)
    if angle_mark and angle_a is not None:
        parts = _names(angle_mark)
        if len(parts) == 1 and parts[0] in names:
            i = names.index(parts[0])
            state.show_angle(
                names[(i + 1) % 4], parts[0], names[(i - 1) % 4], angle_a, angle_mark
            )
        elif len(parts) == 3:
            state.show_angle(parts[0], parts[1], parts[2], angle_a, angle_mark)
    return True


_CIRCLE_BASE = re.compile(
    rf"^(?:cho\s+)?(?P<half>nửa\s+)?đường\s+tròn\s*(?:\(\s*(?P<c>{_PT})\s*(?:[;,]\s*(?:R\s*=\s*)?(?P<r>{_QTY}))?\s*\)"
    rf"|tâm\s+(?P<c2>{_PT})(?:\s*,?\s*bán\s+kính\s+(?:R\s*=\s*)?(?P<r2>{_QTY}))?)"
    rf"(?:\s*,?\s*(?:có\s+)?đường\s+kính\s+(?P<d>{_PT}{_PT})(?:\s*=\s*(?P<dq>{_QTY}))?)?\s*$",
    re.IGNORECASE,
)


def _circle_base(state: ConstructionState, sentence: str) -> bool:
    match = _CIRCLE_BASE.match(sentence)
    if not match:
        return False
    name = match.group("c") or match.group("c2")
    raw_r = match.group("r") or match.group("r2")
    radius = _DEFAULT_RADIUS
    radius_label: str | None = None
    if not raw_r and not match.group("dq"):
        state.mark_free()
    if raw_r:
        q = state.quantity(raw_r)
        if q.numeric:
            state.symbol_scale["R"] = q.value
            radius = q.value
            radius_label = f"R = {q.label}"
    if match.group("dq"):
        q = state.quantity(match.group("dq"))
        radius = q.value / 2
        if q.numeric:
            state.symbol_scale["R"] = radius
    if match.group("d") and all(n in state.points for n in _two(match.group("d"))):
        return False
    if name in state.points:
        center = state.points[name]
    else:
        center = (0.0, 0.0)
        state.define(name, center)
    state.add_circle(
        Circle(name, center, radius, name, upper_half_only=bool(match.group("half")))
    )
    if match.group("d"):
        a, b = _two(match.group("d"))
        state.define(a, _add(center, (-radius, 0.0)))
        state.define(b, _add(center, (radius, 0.0)))
        state.seg(a, b)
        if match.group("dq"):
            state.show_length(a, b, state.quantity(match.group("dq")))
    elif radius_label:
        state.radius_labels.append((name, radius_label))
    return True


# --------------------------------------------------------------------------
# Construction steps
# --------------------------------------------------------------------------


def _free_angle_on_circle(
    state: ConstructionState, circle: Circle, lo: float = 0.0, hi: float = 360.0
) -> float:
    taken = [
        _angle_of(_sub(p, circle.center))
        for n, p in state.points.items()
        if state.on_circle(n, circle)
    ]
    outside = [
        _angle_of(_sub(p, circle.center))
        for n, p in state.points.items()
        if not state.on_circle(n, circle) and _norm(_sub(p, circle.center)) > _EPS
    ]
    best, best_score = lo, -1.0
    steps = int((hi - lo) / 3)
    for i in range(1, steps):
        t = lo + i * (hi - lo) / steps
        gaps = [abs((t - u + 180) % 360 - 180) for u in taken + outside]
        # Beyond 55° extra separation does not help; capping it keeps a free point off
        # symmetric spots (straight above a diameter's centre) where later feet coincide.
        score = min(min(gaps), 55.0) if gaps else 180.0
        score -= 0.02 * abs((t - 62) % 360 - 0)  # mild preference for the upper right
        if score > best_score:
            best, best_score = t, score
    return best


_POINT_ON_CIRCLE = re.compile(
    rf"^(?:lấy\s+|cho\s+)?(?:một\s+|hai\s+)?điểm\s+(?P<n>{_PT})\s+(?:di\s+động\s+|bất\s+kì\s+|bất\s+kỳ\s+)?(?:nằm\s+)?(?:thuộc|trên)\s+"
    rf"(?:(?P<arc>cung\s+(?P<size>nhỏ|lớn)?\s*(?P<ab>{_PT}{_PT}))|(?P<half>nửa\s+)?(?:đường\s+tròn\s*)?(?:\((?P<c>{_PT})\))?)"
    rf"(?:\s+(?:của\s+)?(?:đường\s+tròn\s*)?(?:\((?P<c3>{_PT})\))?)?"
    rf"(?P<rest>.*)$",
    re.IGNORECASE,
)


def _point_on_circle(state: ConstructionState, sentence: str) -> bool:
    match = _POINT_ON_CIRCLE.match(sentence)
    if not match:
        return False
    rest = match.group("rest") or ""
    if (
        match.group("arc") is None
        and match.group("c") is None
        and not re.search(
            r"đường\s+tròn", sentence[: len(sentence) - len(rest)], re.IGNORECASE
        )
    ):
        return False
    name = match.group("n")
    circle = state.circle(match.group("c") or match.group("c3"))
    center, r = circle.center, circle.radius
    if m := re.search(
        rf"sao\s+cho\s+góc\s+({_PTS})\s*=\s*{_ANGLE}", rest, re.IGNORECASE
    ):
        parts = _names(m.group(1))
        degrees = float(m.group("deg").replace(",", "."))
        if len(parts) != 3 or name not in (parts[0], parts[2]):
            raise ConstructionError(
                "UNSUPPORTED_VISUAL_SCOPE", f"Chưa hỗ trợ điều kiện góc {m.group(1)}."
            )
        ref = parts[2] if parts[0] == name else parts[0]
        vertex = parts[1]
        if vertex == circle.center_name:
            base = _angle_of(_sub(state.pt(ref), center))
            candidates = [base + degrees, base - degrees]
        elif state.on_circle(vertex, circle) and state.on_circle(ref, circle):
            # Inscribed angle at vertex subtending arc ref-name: central = 2 * angle.
            base = _angle_of(_sub(state.pt(ref), center))
            candidates = [base + 2 * degrees, base - 2 * degrees]
        else:
            raise ConstructionError(
                "UNSUPPORTED_VISUAL_SCOPE", f"Chưa hỗ trợ điều kiện góc {m.group(1)}."
            )
        options = [_polar(center, r, t) for t in candidates]
        if circle.upper_half_only:
            options = [p for p in options if p[1] >= center[1] - 1e-9] or options
        options = [
            p
            for p in options
            if all(_norm(_sub(p, q)) > 1e-6 for q in state.points.values())
        ] or options
        state.define(name, options[0])
        state.seg(vertex, name)
        state.seg(vertex, ref)
        state.show_angle(ref, vertex, name, degrees, m.group(1))
        return True
    if m := re.search(rf"sao\s+cho\s+({_PT}{_PT})\s*=\s*({_QTY})", rest, re.IGNORECASE):
        p, q = _two(m.group(1))
        ref = q if p == name else p
        if name not in (p, q):
            raise ConstructionError(
                "UNSUPPORTED_VISUAL_SCOPE", f"Chưa hỗ trợ điều kiện {m.group(1)}."
            )
        qty = state.quantity(m.group(2))
        if not state.on_circle(ref, circle):
            raise ConstructionError(
                "UNSUPPORTED_VISUAL_SCOPE",
                "Dây cung phải xuất phát từ một điểm trên đường tròn.",
            )
        if qty.value > 2 * r + 1e-9:
            raise ConstructionError(
                "INVALID_GIVEN_QUANTITY", "Dây cung dài hơn đường kính."
            )
        half = math.degrees(2 * math.asin(min(1.0, qty.value / (2 * r))))
        base = _angle_of(_sub(state.pt(ref), center))
        options = [_polar(center, r, base + half), _polar(center, r, base - half)]
        if circle.upper_half_only:
            options = [o for o in options if o[1] >= center[1] - 1e-9] or options
        state.define(name, options[0])
        state.seg(ref, name)
        state.show_length(ref, name, qty)
        return True
    lo, hi = 0.0, 360.0
    if match.group("arc"):
        a, b = _two(match.group("ab"))
        ta = _angle_of(_sub(state.pt(a), center))
        tb = _angle_of(_sub(state.pt(b), center))
        span = (tb - ta) % 360
        small = (match.group("size") or "nhỏ").lower() == "nhỏ"
        if (span <= 180) == small:
            lo, hi = ta, ta + span
        else:
            lo, hi = tb, tb + (360 - span)
        t = lo + 0.38 * (hi - lo)
        if re.search(r"chính\s+giữa", sentence, re.IGNORECASE):
            t = (lo + hi) / 2
        else:
            state.mark_free()
        state.define(name, _polar(center, r, t))
        return True
    if circle.upper_half_only or match.group("half"):
        lo, hi = 0.0, 180.0
    state.mark_free()
    state.define(name, _polar(center, r, _free_angle_on_circle(state, circle, lo, hi)))
    return True


_POINT_OUTSIDE = re.compile(
    rf"^(?:lấy\s+|cho\s+)?(?:một\s+)?điểm\s+(?P<n>{_PT})\s+(?:nằm\s+|ở\s+)?(?:bên\s+)?(?P<io>ngoài|trong)\s+"
    rf"(?:đường\s+tròn\s*)?(?:\((?P<c>{_PT})(?:\s*[;,]\s*(?:R\s*=\s*)?(?P<r>{_QTY}))?\))?(?P<rest>.*)$",
    re.IGNORECASE,
)


def _point_outside(state: ConstructionState, sentence: str) -> bool:
    match = _POINT_OUTSIDE.match(sentence)
    if not match:
        return False
    name = match.group("n")
    key = match.group("c")
    if key and key not in state.circles:
        # "Từ điểm M ở ngoài (O; R) ..." introduces the circle together with the point.
        _circle_base(
            state,
            (
                f"đường tròn ({key}; {match.group('r')})"
                if match.group("r")
                else f"đường tròn ({key})"
            ),
        )
    elif match.group("r"):
        raise ConstructionError(
            "INVALID_GEOMETRY_SPECIFICATION", f"Đường tròn ({key}) đã có bán kính."
        )
    circle = state.circle(key)
    rest = match.group("rest") or ""
    outside = match.group("io").lower() == "ngoài"
    distance = circle.radius * (2.0 if outside else 0.45)
    shown: Quantity | None = None
    if "sao cho" not in rest.lower():
        state.mark_free()
    if m := re.search(rf"sao\s+cho\s+({_PT}{_PT})\s*=\s*({_QTY})", rest, re.IGNORECASE):
        p, q = _two(m.group(1))
        if {p, q} != {name, circle.center_name}:
            raise ConstructionError(
                "UNSUPPORTED_VISUAL_SCOPE", f"Chưa hỗ trợ điều kiện {m.group(1)}."
            )
        shown = state.quantity(m.group(2))
        distance = shown.value
    elif rest.strip() and not re.fullmatch(r"\s*(?:\(.*\))?\s*", rest):
        raise ConstructionError(
            "UNSUPPORTED_VISUAL_SCOPE", f"Chưa hiểu điều kiện '{rest.strip()}'."
        )
    if outside and distance <= circle.radius + 1e-9:
        raise ConstructionError(
            "INVALID_GIVEN_QUANTITY", f"Điểm {name} phải nằm ngoài đường tròn."
        )
    if not outside and distance >= circle.radius - 1e-9:
        raise ConstructionError(
            "INVALID_GIVEN_QUANTITY", f"Điểm {name} phải nằm trong đường tròn."
        )
    direction = 180.0 if outside else 205.0
    state.define(name, _polar(circle.center, distance, direction))
    if shown is not None and circle.center_name:
        state.seg(circle.center_name, name)
        state.show_length(circle.center_name, name, shown)
    return True


_CHORD = re.compile(
    rf"^(?:cho\s+|vẽ\s+|kẻ\s+)?(?:một\s+)?dây(?:\s+cung)?\s+(?P<ab>{_PT}{_PT})(?P<rest>.*)$",
    re.IGNORECASE,
)


def _chord(state: ConstructionState, sentence: str) -> bool:
    match = _CHORD.match(sentence)
    if not match:
        return False
    a, b = _two(match.group("ab"))
    if a in state.points and b in state.points:
        return False
    rest = match.group("rest")
    circle = state.circle(
        m.group(1) if (m := re.search(rf"\(({_PT})\)", rest)) else None
    )
    length = 1.55 * circle.radius
    qty = None
    if not re.search(r"=", rest):
        state.mark_free()
    if m := re.search(rf"=\s*({_QTY})", rest):
        qty = state.quantity(m.group(1))
        length = qty.value
    if length >= 2 * circle.radius - 1e-9 and not re.search(
        r"đường\s+kính", rest, re.IGNORECASE
    ):
        if length > 2 * circle.radius + 1e-9:
            raise ConstructionError(
                "INVALID_GIVEN_QUANTITY", "Dây cung dài hơn đường kính."
            )
    half = math.degrees(math.asin(min(1.0, length / (2 * circle.radius))))
    state.define(a, _polar(circle.center, circle.radius, 270 - half))
    state.define(b, _polar(circle.center, circle.radius, 270 + half))
    state.seg(a, b)
    if qty is not None:
        state.show_length(a, b, qty)
    return True


_ON_SEGMENT = re.compile(
    rf"^(?:lấy\s+|cho\s+)?(?:một\s+)?điểm\s+(?P<n>{_PT})\s+(?:bất\s+kì\s+|bất\s+kỳ\s+)?(?:nằm\s+)?(?:thuộc|trên)\s+"
    rf"(?P<what>cạnh|đoạn(?:\s+thẳng)?|đường\s+thẳng|tia)\s+(?P<ab>{_PT}{_PT})(?P<rest>.*)$",
    re.IGNORECASE,
)


def _on_segment(state: ConstructionState, sentence: str) -> bool:
    match = _ON_SEGMENT.match(sentence)
    if not match:
        return False
    name = match.group("n")
    a, b = _two(match.group("ab"))
    pa, pb = state.pt(a), state.pt(b)
    rest = match.group("rest") or ""
    t = 0.38
    shown = None
    if "sao cho" not in rest.lower():
        state.mark_free()
    if m := re.search(
        rf"sao\s+cho\s+({_PT}{_PT})\s*=\s*(\d+(?:[.,]\d+)?)\s*({_PT}{_PT})(?![\s]*=)",
        rest,
        re.IGNORECASE,
    ):
        p1, p2 = _two(m.group(1))
        q1, q2 = _two(m.group(3))
        k = float(m.group(2).replace(",", "."))
        if {p1, p2} == {a, name} and {q1, q2} == {name, b}:
            t = k / (k + 1)
        elif {p1, p2} == {b, name} and {q1, q2} == {name, a}:
            t = 1 / (k + 1)
        else:
            raise ConstructionError(
                "UNSUPPORTED_VISUAL_SCOPE", f"Chưa hỗ trợ tỉ số {m.group(0)}."
            )
    elif m := re.search(
        rf"sao\s+cho\s+({_PT}{_PT})\s*=\s*({_QTY})", rest, re.IGNORECASE
    ):
        p, q = _two(m.group(1))
        shown = state.quantity(m.group(2))
        length = _norm(_sub(pb, pa))
        if {p, q} == {a, name}:
            t = shown.value / length
        elif {p, q} == {b, name}:
            t = 1 - shown.value / length
        else:
            raise ConstructionError(
                "UNSUPPORTED_VISUAL_SCOPE", f"Chưa hỗ trợ điều kiện {m.group(1)}."
            )
        if match.group("what").lower().startswith(("cạnh", "đoạn")) and not 0 < t < 1:
            raise ConstructionError(
                "INVALID_GIVEN_QUANTITY", f"Điểm {name} không nằm trên đoạn {a}{b}."
            )
    elif rest.strip() and not re.fullmatch(r"\s*(?:\(.*\))?\s*", rest):
        raise ConstructionError(
            "UNSUPPORTED_VISUAL_SCOPE", f"Chưa hiểu điều kiện '{rest.strip()}'."
        )
    state.define(name, _add(pa, _mul(_sub(pb, pa), t)))
    state.seg(a, b)
    state.seg(a, name)
    state.seg(name, b)
    if shown is not None:
        length_match = re.search(rf"({_PT}{_PT})\s*=", rest)
        if length_match is None:
            raise ConstructionError(
                "UNSUPPORTED_VISUAL_SCOPE", f"Chưa hiểu điều kiện '{rest.strip()}'."
            )
        p, q = _two(length_match.group(1))
        state.show_length(p, q, shown)
    return True


_EXTENSION = re.compile(
    rf"^(?:trên\s+)?(?P<opp>tia\s+đối\s+của\s+)?tia\s+(?P<ray>{_PT}{_PT})\s+(?:lấy\s+)?(?:điểm\s+)?(?P<n>{_PT})\s+sao\s+cho\s+"
    rf"(?P<seg>{_PT}{_PT})\s*=\s*(?:(?P<q>{_QTY})|(?P<eq>{_PT}{_PT}))\s*$",
    re.IGNORECASE,
)


def _extension(state: ConstructionState, sentence: str) -> bool:
    match = _EXTENSION.match(sentence)
    if not match:
        return False
    o, through = _two(match.group("ray"))
    name = match.group("n")
    p, q = _two(match.group("seg"))
    if o not in (p, q) or name not in (p, q):
        raise ConstructionError(
            "UNSUPPORTED_VISUAL_SCOPE", "Độ dài phải đo từ gốc tia."
        )
    origin = state.pt(o)
    direction = _unit(_sub(state.pt(through), origin))
    if match.group("opp"):
        direction = _mul(direction, -1)
    if match.group("q"):
        qty = state.quantity(match.group("q"))
        length = qty.value
    else:
        e1, e2 = _two(match.group("eq"))
        length = _norm(_sub(state.pt(e1), state.pt(e2)))
        qty = None
    state.define(name, _add(origin, _mul(direction, length)))
    state.seg(o, name)
    state.seg(o, through)
    if qty is not None:
        state.show_length(o, name, qty)
    return True


_MIDPOINT = re.compile(
    rf"^(?:gọi\s+)?(?P<ns>{_PT}(?:\s*,\s*{_PT})*(?:\s*(?:,|và)\s*{_PT})?)\s+(?:lần\s+lượt\s+)?là\s+(?:các\s+)?trung\s+điểm\s+"
    rf"(?:của\s+)?(?:các\s+)?(?:đoạn(?:\s+thẳng)?\s+|cạnh\s+)?(?P<ss>.+)$",
    re.IGNORECASE,
)


def _midpoint(state: ConstructionState, sentence: str) -> bool:
    match = _MIDPOINT.match(sentence)
    if not match:
        return False
    names = _names(match.group("ns"))
    segments = _list_items(
        re.sub(r"(?:đoạn(?:\s+thẳng)?|cạnh)\s+", "", match.group("ss"))
    )
    if len(names) != len(segments):
        raise ConstructionError(
            "PROBLEM_EXTRACTION_AMBIGUOUS", "Số trung điểm không khớp số đoạn thẳng."
        )
    for name, seg in zip(names, segments, strict=True):
        a, b = _two(seg)
        state.define(name, _mul(_add(state.pt(a), state.pt(b)), 0.5))
        state.seg(a, b)
        state.seg(a, name)
        state.seg(name, b)
    return True


def _triangle_of(
    state: ConstructionState, vertex: str, explicit: str | None
) -> tuple[str, str]:
    if explicit:
        tri = _three(explicit)
        if vertex not in tri:
            raise ConstructionError(
                "INVALID_GEOMETRY_SPECIFICATION",
                f"{vertex} không là đỉnh của tam giác {explicit}.",
            )
        return tuple(v for v in tri if v != vertex)  # type: ignore[return-value]
    for poly in reversed(state.polygons):
        if len(poly) == 3 and vertex in poly:
            return tuple(v for v in poly if v != vertex)  # type: ignore[return-value]
    for poly in reversed(state.polygons):
        if len(poly) != 4 or vertex not in poly:
            continue
        i = poly.index(vertex)
        adjacent = [(poly[i], poly[(i + 1) % 4]), (poly[i], poly[(i - 1) % 4])]
        opposite = [
            (poly[(i + 1) % 4], poly[(i + 2) % 4]),
            (poly[(i + 2) % 4], poly[(i + 3) % 4]),
        ]
        for p, q in opposite:
            dpq = _unit(_sub(state.pt(q), state.pt(p)))
            for u, v in adjacent:
                if abs(_cross(dpq, _unit(_sub(state.pt(v), state.pt(u))))) < 1e-6:
                    return p, q
    raise ConstructionError(
        "UNDEFINED_TRIANGLE", f"Không xác định được tam giác chứa đỉnh {vertex}."
    )


_ALTITUDES = re.compile(
    rf"^(?:kẻ\s+|vẽ\s+|cho\s+)?(?:các\s+|ba\s+|hai\s+)?đường\s+(?P<what>cao|trung\s+tuyến|phân\s+giác)\s+"
    rf"(?P<list>{_PT}{_PT}(?:\s*(?:,|và)\s*{_PT}{_PT})*)"
    rf"(?:\s+(?:xuống|xuống\s+cạnh|của\s+cạnh|ứng\s+với\s+cạnh)\s+(?P<base>{_PT}{_PT}))?"
    rf"(?:\s+của\s+tam\s+giác\s+(?P<tri>{_PT}{_PT}{_PT}))?(?:\s+(?:cắt\s+nhau|đồng\s+quy)\s+tại\s+(?P<h>{_PT}))?\s*(?:\(.*\))?$",
    re.IGNORECASE,
)


def _altitudes(state: ConstructionState, sentence: str) -> bool:
    match = _ALTITUDES.match(sentence)
    if not match:
        return False
    what = re.sub(r"\s+", " ", match.group("what").lower())
    pairs = [_two(item) for item in _list_items(match.group("list"))]
    for vertex, foot in pairs:
        if match.group("base") and len(pairs) == 1:
            b, c = _two(match.group("base"))
            if vertex in (b, c):
                raise ConstructionError(
                    "INVALID_GEOMETRY_SPECIFICATION", f"Cạnh {b}{c} chứa đỉnh {vertex}."
                )
        else:
            b, c = _triangle_of(state, vertex, match.group("tri"))
        pv, pb, pc = state.pt(vertex), state.pt(b), state.pt(c)
        if what == "cao":
            position = _foot(pv, pb, pc)
        elif what == "trung tuyến":
            position = _mul(_add(pb, pc), 0.5)
        else:
            lb, lc = _norm(_sub(pb, pv)), _norm(_sub(pc, pv))
            position = _add(pb, _mul(_sub(pc, pb), lb / (lb + lc)))
        state.define(foot, position)
        state.seg(vertex, foot)
        state.seg(b, c)
        state.seg(b, foot)
        state.seg(foot, c)
        if what == "cao":
            arm = b if _norm(_sub(pb, position)) > 1e-6 else c
            state.right(foot, vertex, arm)
    if match.group("h"):
        (v1, f1), (v2, f2) = pairs[0], pairs[1]
        p1, p2 = state.pt(v1), state.pt(v2)
        hit = _line_intersection(p1, _sub(state.pt(f1), p1), p2, _sub(state.pt(f2), p2))
        state.define(match.group("h"), hit)
        for v, f in pairs:
            state.seg(v, match.group("h"))
            state.seg(f, match.group("h"))
    return True


_PERPENDICULAR = re.compile(
    rf"^(?:kẻ|vẽ|hạ|từ\s+{_PT}\s+kẻ)\s+(?P<seg>{_PT}{_PT})\s+vuông\s+góc\s+với\s+(?:đường\s+thẳng\s+|cạnh\s+|đoạn(?:\s+thẳng)?\s+)?"
    rf"(?P<line>{_PT}{_PT})(?:\s*(?:\(|tại\s+)\s*(?P<at>{_PT})?[^)]*\)?)?\s*$",
    re.IGNORECASE,
)


def _perpendicular(state: ConstructionState, sentence: str) -> bool:
    match = _PERPENDICULAR.match(sentence)
    if not match:
        return False
    p, q = _two(match.group("seg"))
    a, b = _two(match.group("line"))
    source, foot = (p, q) if q not in state.points else (q, p)
    if match.group("at"):
        foot = match.group("at")
        source = q if p == foot else p
    position = _foot(state.pt(source), state.pt(a), state.pt(b))
    state.define(foot, position)
    state.seg(source, foot)
    state.seg(a, b)
    state.seg(a, foot)
    state.seg(foot, b)
    arm = a if _norm(_sub(state.pt(a), position)) > 1e-6 else b
    state.right(foot, source, arm)
    return True


_PROJECTION = re.compile(
    rf"^(?:gọi\s+)?(?P<ns>{_PT}(?:\s*(?:,|và)\s*{_PT})*)\s+(?:lần\s+lượt\s+)?là\s+(?:các\s+)?(?:hình\s+chiếu(?:\s+vuông\s+góc)?|chân\s+(?:các\s+)?đường\s+vuông\s+góc)\s+"
    rf"(?:của|kẻ\s+từ|hạ\s+từ)\s+(?P<src>{_PT})\s+(?:trên|lên|xuống|đến)\s+(?:các\s+)?(?:đường\s+thẳng\s+|cạnh\s+)?(?P<lines>.+)$",
    re.IGNORECASE,
)


def _projection(state: ConstructionState, sentence: str) -> bool:
    match = _PROJECTION.match(sentence)
    if not match:
        return False
    names = _names(match.group("ns"))
    lines = [
        _two(re.sub(r"^(?:đường\s+thẳng|cạnh)\s+", "", item))
        for item in _list_items(match.group("lines"))
    ]
    if len(names) != len(lines):
        raise ConstructionError(
            "PROBLEM_EXTRACTION_AMBIGUOUS", "Số hình chiếu không khớp số đường thẳng."
        )
    source = match.group("src")
    for name, (a, b) in zip(names, lines, strict=True):
        position = _foot(state.pt(source), state.pt(a), state.pt(b))
        state.define(name, position)
        state.seg(source, name)
        state.seg(a, b)
        state.seg(a, name)
        state.seg(name, b)
        arm = a if _norm(_sub(state.pt(a), position)) > 1e-6 else b
        state.right(name, source, arm)
    return True


_TANGENTS_FROM = re.compile(
    rf"^(?:từ\s+(?:điểm\s+)?{_PT}\s+)?(?:kẻ|vẽ)\s+(?:các\s+|hai\s+)?tiếp\s+tuyến\s+(?P<t1>{_PT}{_PT})(?:\s*(?:,|và)\s*(?P<t2>{_PT}{_PT}))?\s+"
    rf"(?:với|của|đến|tới)\s+(?:đường\s+tròn\s*)?(?:\((?P<c>{_PT})\))?(?P<rest>.*)$",
    re.IGNORECASE,
)


def _tangents_from(state: ConstructionState, sentence: str) -> bool:
    match = _TANGENTS_FROM.match(sentence)
    if not match:
        return False
    circle = state.circle(match.group("c"))
    pairs = [_two(match.group("t1"))] + (
        [_two(match.group("t2"))] if match.group("t2") else []
    )
    source = pairs[0][0]
    if any(p[0] != source for p in pairs):
        raise ConstructionError(
            "INVALID_GEOMETRY_SPECIFICATION",
            "Các tiếp tuyến phải chung điểm xuất phát.",
        )
    ps = state.pt(source)
    oa = _sub(ps, circle.center)
    dist = _norm(oa)
    if dist <= circle.radius + 1e-9:
        raise ConstructionError(
            "POINT_NOT_OUTSIDE",
            f"Điểm {source} không nằm ngoài đường tròn nên không kẻ được tiếp tuyến.",
        )
    half = math.degrees(math.acos(circle.radius / dist))
    base = _angle_of(oa)
    touches = [
        _polar(circle.center, circle.radius, base - half),
        _polar(circle.center, circle.radius, base + half),
    ]
    touches.sort(key=lambda p: (-round(p[1], 6), p[0]))
    for (s, touch_name), position in zip(pairs, touches, strict=False):
        state.define(touch_name, position)
        state.seg(s, touch_name)
        if circle.center_name:
            state.seg(circle.center_name, touch_name)
            state.right(touch_name, circle.center_name, s)
    return True


_TANGENT_AT = re.compile(
    rf"^(?:các\s+)?tiếp\s+tuyến\s+(?:tại\s+(?P<m>{_PT})(?:\s*(?:và|,)\s*(?P<m2>{_PT}))?)\s*(?:(?:của|với)\s+)?(?:đường\s+tròn\s*)?(?:\((?P<c>{_PT})\))?\s*"
    rf"cắt\s+(?:nhau\s+tại\s+(?P<meet>{_PT})|(?P<targets>.+?)\s+(?:lần\s+lượt\s+)?(?:ở|tại)\s+(?P<names>.+?))\s*(?:\(.*\))?$",
    re.IGNORECASE,
)


def _tangent_at(state: ConstructionState, sentence: str) -> bool:
    match = _TANGENT_AT.match(sentence)
    if not match:
        return False
    circle = state.circle(match.group("c"))
    touch_names = [match.group("m")] + (
        [match.group("m2")] if match.group("m2") else []
    )
    directions = []
    for touch in touch_names:
        if not state.on_circle(touch, circle):
            raise ConstructionError(
                "POINT_NOT_ON_CIRCLE", f"Điểm {touch} không thuộc đường tròn."
            )
        directions.append(_rotate(_sub(state.pt(touch), circle.center), 90))
    if match.group("meet"):
        if len(touch_names) != 2:
            raise ConstructionError(
                "INVALID_GEOMETRY_SPECIFICATION", "Cần hai tiếp tuyến để cắt nhau."
            )
        hit = _line_intersection(
            state.pt(touch_names[0]),
            directions[0],
            state.pt(touch_names[1]),
            directions[1],
        )
        meet = match.group("meet")
        state.define(meet, hit)
        created = [meet]
        for touch in touch_names:
            state.seg(touch, meet)
    else:
        if len(touch_names) != 1:
            raise ConstructionError(
                "UNSUPPORTED_VISUAL_SCOPE", "Chưa hỗ trợ cách viết tiếp tuyến này."
            )
        created = _meet_targets(
            state,
            touch_names[0],
            state.pt(touch_names[0]),
            directions[0],
            match.group("targets"),
            match.group("names"),
            sentence,
        )
        for name in created:
            state.seg(touch_names[0], name)
    for touch in touch_names:
        if circle.center_name:
            state.seg(circle.center_name, touch)
            other = next(
                (
                    n
                    for n in created
                    if _norm(_sub(state.pt(n), state.pt(touch))) > 1e-6
                ),
                None,
            )
            if other:
                state.right(touch, circle.center_name, other)
    return True


_DIAMETER = re.compile(
    rf"^(?:kẻ|vẽ)\s+đường\s+kính\s+(?P<ab>{_PT}{_PT})\s*(?:của\s+)?(?:đường\s+tròn\s*)?(?:\((?P<c>{_PT})\))?\s*$",
    re.IGNORECASE,
)


def _diameter(state: ConstructionState, sentence: str) -> bool:
    match = _DIAMETER.match(sentence)
    if not match:
        return False
    a, b = _two(match.group("ab"))
    circle = state.circle(match.group("c"))
    if a in state.points:
        state.define(b, _sub(_mul(circle.center, 2), state.pt(a)))
    elif b in state.points:
        state.define(a, _sub(_mul(circle.center, 2), state.pt(b)))
    else:
        state.mark_free()
        t = _free_angle_on_circle(state, circle)
        state.define(a, _polar(circle.center, circle.radius, t + 180))
        state.define(b, _polar(circle.center, circle.radius, t))
    state.seg(a, b)
    return True


_INTERSECTION = re.compile(
    rf"^(?:gọi\s+)?(?P<n>{_PT})\s+là\s+giao\s+điểm\s+(?:thứ\s+hai\s+)?(?:của\s+)?(?:hai\s+đường\s+(?:thẳng|chéo)\s+|đường\s+thẳng\s+|các\s+đường\s+thẳng\s+|đoạn(?:\s+thẳng)?\s+|tia\s+)?"
    rf"(?P<l1>{_PT}{_PT}|\({_PT}\)|đường\s+tròn\s*\({_PT}\))\s+(?:và|với)\s+(?:đường\s+thẳng\s+|đoạn(?:\s+thẳng)?\s+|tia\s+)?(?P<l2>{_PT}{_PT}|(?:đường\s+tròn\s*)?\({_PT}\)|đường\s+tròn)\s*(?P<rest>.*)$",
    re.IGNORECASE,
)

_CUTS = re.compile(
    rf"^(?:(?:đường\s+thẳng|tia|đoạn(?:\s+thẳng)?|các\s+đường\s+thẳng|hai\s+đường\s+thẳng|hai\s+đường\s+chéo)\s+)?(?P<l1>{_PT}{_PT})\s+(?P<ray>)"
    rf"(?:và\s+(?P<l2>{_PT}{_PT})\s+cắt\s+nhau\s+tại\s+(?P<n>{_PT})|cắt\s+(?P<targets>.+?)\s+(?:lần\s+lượt\s+)?(?:ở|tại)\s+(?:điểm\s+thứ\s+hai\s+|các\s+điểm\s+|điểm\s+)?(?P<names>.+?))\s*(?P<rest>\(.*\))?$",
    re.IGNORECASE,
)


def _intersection(state: ConstructionState, sentence: str) -> bool:
    match = _INTERSECTION.match(sentence)
    if match:
        l1, l2 = match.group("l1"), match.group("l2")
        rest = match.group("rest") or ""
        if rest.strip() and not re.fullmatch(r"\s*(?:\(.*\))?\s*", rest):
            return False
        circle_side = next(
            (x for x in (l1, l2) if "(" in x or "tròn" in x.lower()), None
        )
        if circle_side is None:
            a, b = _two(l1)
            c, d = _two(l2)
            pa, pc = state.pt(a), state.pt(c)
            hit = _line_intersection(
                pa, _sub(state.pt(b), pa), pc, _sub(state.pt(d), pc)
            )
            name = match.group("n")
            state.define(name, hit)
            for p, q in ((a, b), (c, d)):
                state.seg(p, q)
                state.seg(p, name)
                state.seg(q, name)
            return True
        line = l2 if circle_side == l1 else l1
        a, b = _two(line)
        pa = state.pt(a)
        created = _meet_targets(
            state, a, pa, _sub(state.pt(b), pa), circle_side, match.group("n"), sentence
        )
        for name in created:
            state.seg(a, name)
            state.seg(b, name)
        return True
    match = _CUTS.match(sentence)
    if not match:
        return False
    a, b = _two(match.group("l1"))
    if match.group("l2"):
        c, d = _two(match.group("l2"))
        pa, pc = state.pt(a), state.pt(c)
        name = match.group("n")
        state.define(
            name,
            _line_intersection(pa, _sub(state.pt(b), pa), pc, _sub(state.pt(d), pc)),
        )
        for p, q in ((a, b), (c, d)):
            state.seg(p, q)
            state.seg(p, name)
            state.seg(q, name)
        return True
    pa = state.pt(a)
    is_ray = sentence.lower().startswith("tia")
    created = _meet_targets(
        state,
        a,
        pa,
        _sub(state.pt(b), pa),
        match.group("targets"),
        match.group("names"),
        sentence,
        ray=is_ray,
    )
    for name in created:
        state.seg(a, name)
        state.seg(b, name)
    return True


_THROUGH = re.compile(
    rf"^(?:qua\s+(?:điểm\s+)?(?P<p>{_PT})\s+(?:kẻ|vẽ|dựng)\s+(?:một\s+)?(?:đường\s+thẳng|tia|dây(?:\s+cung)?)?\s*(?:{_PT}{_PT}\s+|[dxy]\s+)?"
    rf"|(?:đường\s+thẳng|dây(?:\s+cung)?)\s+(?:đi\s+)?qua\s+(?:điểm\s+)?(?P<p2>{_PT})\s+(?:và\s+)?)"
    rf"(?P<rel>song\s+song|vuông\s+góc)\s+với\s+(?:đường\s+thẳng\s+|cạnh\s+|đoạn(?:\s+thẳng)?\s+)?(?P<ref>{_PT}{_PT})\s*,?\s*"
    rf"cắt\s+(?P<targets>.+?)\s+(?:lần\s+lượt\s+)?(?:ở|tại)\s+(?:điểm\s+thứ\s+hai\s+|các\s+điểm\s+|điểm\s+)?(?P<names>.+?)\s*(?:\(.*\))?$",
    re.IGNORECASE,
)


def _through(state: ConstructionState, sentence: str) -> bool:
    match = _THROUGH.match(sentence)
    if not match:
        return False
    p = match.group("p") or match.group("p2")
    a, b = _two(match.group("ref"))
    origin = state.pt(p)
    direction = _sub(state.pt(b), state.pt(a))
    perpendicular = match.group("rel").lower().startswith("vuông")
    if perpendicular:
        direction = _rotate(direction, 90)
    created = _meet_targets(
        state,
        p,
        origin,
        direction,
        match.group("targets"),
        match.group("names"),
        sentence,
    )
    for name in created:
        state.seg(p, name)
    if len(created) == 2:
        state.seg(created[0], created[1])
    if perpendicular:
        foot = _line_intersection(
            origin, direction, state.pt(a), _sub(state.pt(b), state.pt(a))
        )
        for n, pos in state.points.items():
            if _norm(_sub(pos, foot)) < 1e-6 and created:
                arm = a if _norm(_sub(state.pt(a), pos)) > 1e-6 else b
                other = next((c for c in created if c != n), None) or (
                    p if p != n else None
                )
                if other:
                    state.right(n, other, arm)
                break
    return True


_SECANT = re.compile(
    rf"^(?:từ\s+(?:điểm\s+)?{_PT}\s+)?(?:kẻ|vẽ)\s+(?:một\s+)?cát\s+tuyến\s+(?P<pts>{_PT}{_PT}{_PT})\s+(?:với|của|đến|tới)\s+(?:đường\s+tròn\s*)?(?:\((?P<c>{_PT})\))?(?P<rest>.*)$",
    re.IGNORECASE,
)


def _secant(state: ConstructionState, sentence: str) -> bool:
    match = _SECANT.match(sentence)
    if not match:
        return False
    a, m, n = _three(match.group("pts"))
    circle = state.circle(match.group("c"))
    pa = state.pt(a)
    to_center = _sub(circle.center, pa)
    dist = _norm(to_center)
    if dist <= circle.radius + 1e-9:
        raise ConstructionError(
            "POINT_NOT_OUTSIDE", f"Điểm {a} phải nằm ngoài đường tròn."
        )
    half = math.degrees(math.asin(circle.radius / dist))
    rest = match.group("rest") or ""
    sign = 1.0
    if hint := re.search(
        rf"tia\s+{a}{m}\s+nằm\s+giữa\s+(?:hai\s+)?tia\s+{a}({_PT})\s+và\s+{a}({_PT})",
        rest,
        re.IGNORECASE,
    ):
        for ref in (hint.group(1), hint.group(2)):
            if ref in state.points and ref != circle.center_name:
                sign = 1.0 if _cross(to_center, _sub(state.pt(ref), pa)) > 0 else -1.0
    else:
        upper = [p for k, p in state.points.items() if state.on_circle(k, circle)]
        if upper:
            best = max(upper, key=lambda p: p[1])
            sign = 1.0 if _cross(to_center, _sub(best, pa)) > 0 else -1.0
    state.mark_free()
    direction = _rotate(to_center, sign * half * 0.48)
    hits = _line_circle(pa, direction, circle.center, circle.radius)
    hits.sort(key=lambda h: _norm(_sub(h, pa)))
    state.define(m, hits[0])
    state.define(n, hits[1])
    state.seg(a, m)
    state.seg(m, n)
    return True


_BISECTOR = re.compile(
    rf"^(?:tia\s+|đường\s+)?phân\s+giác\s+(?:của\s+)?góc\s+(?P<ang>{_PT}{_PT}{_PT})\s+cắt\s+(?P<targets>.+?)\s+(?:lần\s+lượt\s+)?(?:ở|tại)\s+(?:điểm\s+thứ\s+hai\s+|điểm\s+)?(?P<names>.+?)\s*(?:\(.*\))?$",
    re.IGNORECASE,
)


def _bisector(state: ConstructionState, sentence: str) -> bool:
    match = _BISECTOR.match(sentence)
    if not match:
        return False
    p, v, q = _three(match.group("ang"))
    pv = state.pt(v)
    direction = _add(_unit(_sub(state.pt(p), pv)), _unit(_sub(state.pt(q), pv)))
    created = _meet_targets(
        state,
        v,
        pv,
        direction,
        match.group("targets"),
        match.group("names"),
        sentence,
        ray=True,
    )
    for name in created:
        state.seg(v, name)
    return True


_CENTER = re.compile(
    rf"^(?:gọi\s+)?(?P<n>{_PT})\s+là\s+(?P<what>trực\s+tâm|trọng\s+tâm|tâm\s+đường\s+tròn\s+(?:ngoại|nội)\s+tiếp)\s+(?:của\s+)?(?:tam\s+giác\s+)?(?P<tri>{_PT}{_PT}{_PT})\s*$",
    re.IGNORECASE,
)


def _center(state: ConstructionState, sentence: str) -> bool:
    match = _CENTER.match(sentence)
    if not match:
        return False
    a, b, c = _three(match.group("tri"))
    pa, pb, pc = state.pt(a), state.pt(b), state.pt(c)
    what = re.sub(r"\s+", " ", match.group("what").lower())
    name = match.group("n")
    if what == "trực tâm":
        position = _line_intersection(
            pa, _rotate(_sub(pc, pb), 90), pb, _rotate(_sub(pc, pa), 90)
        )
    elif what == "trọng tâm":
        position = ((pa[0] + pb[0] + pc[0]) / 3, (pa[1] + pb[1] + pc[1]) / 3)
    elif "ngoại" in what:
        position = _circumcenter(pa, pb, pc)
    else:
        la, lb, lc = _norm(_sub(pb, pc)), _norm(_sub(pa, pc)), _norm(_sub(pa, pb))
        s = la + lb + lc
        position = (
            (la * pa[0] + lb * pb[0] + lc * pc[0]) / s,
            (la * pa[1] + lb * pb[1] + lc * pc[1]) / s,
        )
    state.define(name, position)
    return True


_CIRCLE_DRAW = re.compile(
    rf"^(?:vẽ\s+|dựng\s+|cho\s+|kẻ\s+)?(?P<half>nửa\s+)?đường\s+tròn\s+(?:\((?P<n>{_PT})\)\s+|tâm\s+(?P<n2>{_PT})\s+)?"
    rf"(?:(?P<diam>đường\s+kính\s+(?P<d>{_PT}{_PT}))|(?P<around>(?P<io>ngoại|nội)\s+tiếp(?:\s+(?:của\s+)?(?:tam\s+giác|tứ\s+giác)\s+(?P<poly>{_PTS}))?)|bán\s+kính\s+(?P<rad>{_PT}{_PT}))"
    rf"(?:\s*,?\s*(?:có\s+)?tâm\s+(?:là\s+)?(?P<n3>{_PT}))?\s*$",
    re.IGNORECASE,
)


def _circle_draw(state: ConstructionState, sentence: str) -> bool:
    match = _CIRCLE_DRAW.match(sentence)
    if not match:
        return False
    name = match.group("n") or match.group("n2") or match.group("n3")
    if match.group("diam"):
        a, b = _two(match.group("d"))
        pa, pb = state.pt(a), state.pt(b)
        center = _mul(_add(pa, pb), 0.5)
        radius = _norm(_sub(pa, pb)) / 2
        state.seg(a, b)
    elif match.group("around"):
        if match.group("poly"):
            poly = _names(match.group("poly"))
        elif state.polygons:
            poly = list(state.polygons[-1])
        else:
            raise ConstructionError(
                "UNDEFINED_TRIANGLE",
                "Chưa có tam giác để vẽ đường tròn ngoại/nội tiếp.",
            )
        if match.group("io").lower() == "ngoại":
            center = _circumcenter(*(state.pt(v) for v in poly[:3]))
            radius = _norm(_sub(state.pt(poly[0]), center))
            if (
                len(poly) == 4
                and abs(_norm(_sub(state.pt(poly[3]), center)) - radius) > 1e-4 * radius
            ):
                raise ConstructionError("NOT_CYCLIC", "Tứ giác không nội tiếp được.")
        else:
            if len(poly) != 3:
                raise ConstructionError(
                    "UNSUPPORTED_VISUAL_SCOPE",
                    "Chỉ hỗ trợ đường tròn nội tiếp tam giác.",
                )
            pa, pb, pc = (state.pt(v) for v in poly)
            la, lb, lc = _norm(_sub(pb, pc)), _norm(_sub(pa, pc)), _norm(_sub(pa, pb))
            s = la + lb + lc
            center = (
                (la * pa[0] + lb * pb[0] + lc * pc[0]) / s,
                (la * pa[1] + lb * pb[1] + lc * pc[1]) / s,
            )
            semi = s / 2
            radius = math.sqrt((semi - la) * (semi - lb) * (semi - lc) / semi)
    else:
        a, b = _two(match.group("rad"))
        center = state.pt(name) if name else state.pt(a)
        radius = _norm(_sub(state.pt(a), state.pt(b)))
    key = name or f"c{len(state.circles) + 1}"
    if name:
        state.define(name, center)
    state.add_circle(
        Circle(key, center, radius, name, upper_half_only=bool(match.group("half")))
    )
    return True


_JOIN = re.compile(
    rf"^(?:nối|vẽ\s+(?:các\s+)?(?:đoạn(?:\s+thẳng)?|dây(?:\s+cung)?)|kẻ\s+(?:các\s+)?đoạn(?:\s+thẳng)?)\s+(?P<list>{_PT}{_PT}(?:\s*(?:,|và)\s*{_PT}{_PT})*)\s*(?P<dash>\(?\s*nét\s+đứt\s*\)?)?\s*$",
    re.IGNORECASE,
)


def _join(state: ConstructionState, sentence: str) -> bool:
    match = _JOIN.match(sentence)
    if not match:
        return False
    style = "dashed" if match.group("dash") else "solid"
    for item in _list_items(match.group("list")):
        a, b = _two(item)
        state.pt(a)
        state.pt(b)
        state.seg(a, b, style)
    return True


_HANDLERS: tuple[Callable[[ConstructionState, str], bool], ...] = (
    _triangle,
    _quadrilateral,
    _circle_base,
    _chord,
    _point_outside,
    _on_segment,
    _point_on_circle,
    _extension,
    _midpoint,
    _altitudes,
    _projection,
    _perpendicular,
    _tangents_from,
    _tangent_at,
    _diameter,
    _secant,
    _through,
    _bisector,
    _center,
    _circle_draw,
    _intersection,
    _join,
)


# --------------------------------------------------------------------------
# Public parse + layout
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ParsedPlaneConstructionEvidence:
    """Outcome of reading construction sentences."""

    template_id: str = TEMPLATE_ID
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    statements: tuple[str, ...] = ()
    point_names: tuple[str, ...] = ()
    given_lengths: tuple[tuple[str, float, str], ...] = ()
    given_angles: tuple[tuple[str, float], ...] = ()
    # True when some position or size was a default choice (a sketch, not to scale).
    is_sketch: bool = False
    reason: str | None = None
    detail_code: str | None = None
    # True when the text has a construction step (kẻ, vẽ, gọi...) this grammar could not
    # draw: a base-shape-only figure would then silently drop that step.
    has_undrawn_step: bool = False


_GEOMETRY_HINT = re.compile(
    r"tam\s+giác|đường\s+tròn|hình\s+(?:vuông|chữ\s+nhật|bình\s+hành|thoi|thang)|tứ\s+giác",
    re.IGNORECASE,
)


_FROM_OUTSIDE = re.compile(
    rf"^từ\s+(?:một\s+)?điểm\s+(?P<n>{_PT})\s+(?P<where>(?:nằm\s+|ở\s+)?(?:bên\s+)?ngoài\s+(?:đường\s+tròn\s*)?\([^)]*\))\s*,?\s*"
    rf"(?P<verb>kẻ|vẽ)\s+(?P<rest>.+)$",
    re.IGNORECASE,
)
_EMBEDDED_LINE = re.compile(
    rf"(?:\s*,\s*|\s+(?:có|với)\s+)(?P<clause>đường\s+(?:cao|trung\s+tuyến|phân\s+giác)\s+{_PT}{_PT})(?=\s*(?:,|$|\s+và\b))",
    re.IGNORECASE,
)
_DATA_ONLY = re.compile(
    rf"^(?:cho\s+biết|biết\s+rằng|biết|với|có)?\s*"
    rf"(?:(?:góc\s+{_PTS}|{_PT}{_PT})\s*=\s*[^,;]+?)(?:\s*(?:,|và)\s*(?:(?:góc\s+{_PTS}|{_PT}{_PT})\s*=\s*[^,;]+?))*\s*$",
    re.IGNORECASE,
)


def _rewrite_sentences(sentences: list[str]) -> list[str]:
    """Bring common textbook phrasings onto one-step-per-sentence grammar."""
    out: list[str] = []
    for sentence in sentences:
        if m := _FROM_OUTSIDE.match(sentence):
            # "Từ điểm M ở ngoài (O; R) vẽ hai tiếp tuyến MA, MB" = place M, then draw from M.
            circle = re.sub(
                r"^(?:nằm|ở)?\s*(?:bên\s+)?ngoài\s+",
                "",
                m.group("where"),
                flags=re.IGNORECASE,
            )
            out.append(f"điểm {m.group('n')} nằm ngoài {circle}")
            out.append(f"Từ {m.group('n')} {m.group('verb')} {m.group('rest')}")
            continue
        if re.match(r"^(?:cho\s+)?tam\s+giác", sentence, re.IGNORECASE):
            # "Cho tam giác ABC vuông tại A có đường cao AH, AB = 6 cm": the altitude is its own step.
            moved = [m.group("clause") for m in _EMBEDDED_LINE.finditer(sentence)]
            if moved:
                sentence = _EMBEDDED_LINE.sub("", sentence).strip(" ,")
                sentence = re.sub(r"\s+(?:có|với)\s*$", "", sentence)
                out.append(sentence)
                out.extend(f"Kẻ {clause}" for clause in moved)
                continue
        if m := re.match(r"^(kẻ|vẽ|dựng)\s+", sentence, re.IGNORECASE):
            parts = re.split(
                r"\s*(?:,|\bvà\b)\s*(?=(?:đường\s+(?:cao|trung\s+tuyến|phân\s+giác|tròn)|tiếp\s+tuyến)\b)",
                sentence[m.end() :],
                flags=re.IGNORECASE,
            )
            if len(parts) > 1:
                out.extend(
                    f"{m.group(1)} {part.strip()}" for part in parts if part.strip()
                )
                continue
        if out and _DATA_ONLY.match(sentence) and not _SKIP_SENTENCE.match(sentence):
            # "Biết AB = 6 cm, AC = 8 cm." completes the base shape stated before.
            data = re.sub(
                r"^(?:cho\s+biết|biết\s+rằng|biết|với|có)\s+",
                "",
                sentence,
                flags=re.IGNORECASE,
            )
            out[0] = (
                f"{out[0]}, {data}"
                if re.search(r"\bcó\b", out[0], re.IGNORECASE)
                else f"{out[0]} có {data}"
            )
            continue
        out.append(sentence)
    return out


def _unused_data(state: ConstructionState, sentence: str) -> str | None:
    """A point name or number the step did not use, or None when all were used."""
    # Upper-case letters that start a word ("Cho", "Kẻ") are not point names.
    names = set(re.findall(r"(?<![a-zà-ỹđ])[A-Z](?:'|\d)?(?![a-zà-ỹđ])", sentence))
    if "R" not in state.points:
        names.discard("R")
    missing = sorted(names - set(state.points))
    if missing:
        return f"điểm {', '.join(missing)}"
    shown = " ".join(
        [g.label for g in state.lengths]
        + [_fmt(g.degrees) for g in state.angles]
        + [text for _, text in state.radius_labels]
        + [_fmt(v) for v in state.symbol_scale.values()]
    ).replace(",", ".")
    plain = re.sub(rf"{_PT}", lambda m: re.sub(r"\d", "", m.group(0)), sentence)
    for m in re.finditer(r"(?<![\d/])(\d+(?:[.,]\d+)?)(?!\s*(?:/|[A-Z]{2}|\d))", plain):
        value = m.group(1).replace(",", ".")
        if not re.search(rf"(?<![\d.]){re.escape(value)}(?![\d])", shown):
            return f"số {m.group(1)}"
    return None


def run_construction(text: str) -> tuple[ConstructionState, tuple[str, ...]]:
    """Run every construction sentence. Raises ConstructionError on failure."""
    state = ConstructionState()
    accepted: list[str] = []
    sentences = [
        s for s in split_construction_sentences(text) if not _SKIP_SENTENCE.match(s)
    ]
    for sentence in _rewrite_sentences(sentences):
        clean = re.sub(
            r"^(?:cho\s+biết|biết\s+rằng|biết)\s+", "", sentence, flags=re.IGNORECASE
        )
        state.begin_step()
        handled = False
        for handler in _HANDLERS:
            if handler(state, clean):
                handled = True
                break
        if not handled:
            raise ConstructionError(
                "UNSUPPORTED_SENTENCE",
                f"Câu dựng hình chưa được hỗ trợ: '{sentence}'.",
                sentence if accepted else None,
            )
        # A step that silently drops a point or a given number would draw a wrong figure.
        if unused := _unused_data(state, clean):
            raise ConstructionError(
                "UNSUPPORTED_SENTENCE",
                f"Câu '{sentence}' có {unused} chưa được dựng trên hình.",
                sentence if accepted else None,
            )
        accepted.append(clean)
        if len(accepted) > MAX_STATEMENTS:
            raise ConstructionError(
                "TOO_MANY_STATEMENTS", "Hình có quá nhiều bước dựng."
            )
    if len(state.points) < 3:
        raise ConstructionError("UNSUPPORTED_VISUAL_SCOPE", "Hình cần ít nhất ba điểm.")
    return state, tuple(accepted)


_POINT_TOKEN = re.compile(r"(?<![a-zà-ỹđA-Z])[A-Z](?:'|\d)?(?![a-zà-ỹđ])")


def figure_point_names(text: str) -> set[str]:
    """Point names in the figure sentences of a text (questions and R excluded)."""
    names: set[str] = set()
    for sentence in split_construction_sentences(text):
        if not _SKIP_SENTENCE.match(sentence):
            names.update(_POINT_TOKEN.findall(sentence))
    return names - {"R"}


_CONSTRUCTION_STEP = re.compile(
    rf"^(?:từ|kẻ|vẽ|hạ|dựng|gọi|lấy|nối|qua|trên|tia|đường\s+thẳng|tiếp\s+tuyến|"
    rf"(?:các|hai|ba)\s+đường|đường\s+(?:cao|kính|trung|phân)|dây)\b|{_PT}{_PT}\s*=",
    re.IGNORECASE,
)


def parse_plane_construction_evidence(stem: str) -> ParsedPlaneConstructionEvidence:
    """Parse a plane-geometry construction; UNSUPPORTED unless every sentence is understood."""
    if not _GEOMETRY_HINT.search(stem or ""):
        return ParsedPlaneConstructionEvidence()
    if re.search(
        r"\b(?:Oxy|Oxyz)\b|hình\s+chóp|lăng\s+trụ|tứ\s+diện|hình\s+hộp|lập\s+phương|y\s*=",
        stem,
    ):
        return ParsedPlaneConstructionEvidence(
            reason="Coordinate or solid geometry is outside the plane construction template.",
            detail_code="UNSUPPORTED_VISUAL_SCOPE",
        )
    try:
        state, statements = run_construction(stem)
        if len(statements) < 2 and state.free:
            # One base shape without data says nothing a figure could show.
            raise ConstructionError(
                "UNSUPPORTED_VISUAL_SCOPE",
                "Một hình cơ bản thiếu số liệu; cần thêm bước dựng hoặc số đo.",
            )
    except (
        ArithmeticError,
        KeyError,
        IndexError,
        TypeError,
        ValueError,
        RecursionError,
    ) as error:
        if not isinstance(error, ConstructionError):
            # A solver bug must not crash the visual job: report the stem as not drawable.
            logger.warning("plane construction solver failed: %s", error, exc_info=True)
            return ParsedPlaneConstructionEvidence(
                match_status=TemplateMatchStatus.UNSUPPORTED,
                reason="Bộ dựng hình gặp lỗi nội bộ với đề này.",
                detail_code="UNSUPPORTED_VISUAL_SCOPE",
            )
        status = (
            TemplateMatchStatus.UNSUPPORTED
            if error.code in ("UNSUPPORTED_SENTENCE", "UNSUPPORTED_VISUAL_SCOPE")
            else TemplateMatchStatus.INVALID
        )
        return ParsedPlaneConstructionEvidence(
            match_status=status,
            has_undrawn_step=bool(
                error.sentence and _CONSTRUCTION_STEP.search(error.sentence)
            ),
            reason=str(error),
            detail_code=(
                "UNSUPPORTED_VISUAL_SCOPE"
                if status == TemplateMatchStatus.UNSUPPORTED
                else "INVALID_GEOMETRY_SPECIFICATION"
            ),
        )
    lengths = tuple(
        (f"{g.a}{g.b}", g.value, g.unit)
        for g in state.lengths
        if g.value is not None and len(g.a) == 1 and len(g.b) == 1
    )
    angles = tuple((g.target, g.degrees) for g in state.angles)
    return ParsedPlaneConstructionEvidence(
        match_status=TemplateMatchStatus.SUPPORTED,
        statements=statements,
        point_names=tuple(state.points),
        given_lengths=lengths,
        given_angles=angles,
        is_sketch=state.free,
    )


# --------------------------------------------------------------------------
# Canvas layout
# --------------------------------------------------------------------------


@dataclass
class CanvasLabel:
    """A text placed on the canvas."""

    key: str
    text: str
    x: float
    y: float
    binding: str | None = None


@dataclass
class PlaneFigureLayout:
    """Canvas-space figure ready to become spec elements."""

    points: dict[str, Vec]
    pieces: list[tuple[str, str, str]]
    circles: list[tuple[str, tuple[Vec, ...]]]
    right_markers: list[tuple[str, str, str]]
    arcs: list[tuple[str, tuple[Vec, ...]]]
    labels: list[CanvasLabel]
    lengths: list[GivenLength]
    angles: list[GivenAngle]


def safe_id(name: str) -> str:
    """Spec-safe identifier for a point name such as A'."""
    return name.replace("'", "p")


def _segment_distance(p: Vec, a: Vec, b: Vec) -> float:
    ab = _sub(b, a)
    length2 = _dot(ab, ab)
    if length2 < _EPS:
        return _norm(_sub(p, a))
    t = max(0.0, min(1.0, _dot(_sub(p, a), ab) / length2))
    return _norm(_sub(p, _add(a, _mul(ab, t))))


Box = tuple[float, float, float, float]  # x0, y0, x1, y1 on the canvas


def _label_half(text: str) -> tuple[float, float]:
    """Half width/height of a centred 18px Latin Modern label (with slack)."""
    return max(7.0, 4.8 * len(text)), 8.0


def _label_box(center: Vec, text: str) -> Box:
    """Approximate ink box of a centred 18px Latin Modern label."""
    half_w, half_h = _label_half(text)
    return (
        center[0] - half_w,
        center[1] - half_h,
        center[0] + half_w,
        center[1] + half_h,
    )


def _label_offset(text: str, direction: Vec, gap: float) -> float:
    """Centre offset that leaves `gap` px between the box edge and its anchor."""
    half_w, half_h = _label_half(text)
    return gap + abs(direction[0]) * half_w + abs(direction[1]) * half_h


def _point_box_distance(p: Vec, box: Box) -> float:
    dx = max(box[0] - p[0], 0.0, p[0] - box[2])
    dy = max(box[1] - p[1], 0.0, p[1] - box[3])
    return math.hypot(dx, dy)


def _segments_cross(a: Vec, b: Vec, c: Vec, d: Vec) -> bool:
    d1, d2 = _cross(_sub(b, a), _sub(c, a)), _cross(_sub(b, a), _sub(d, a))
    d3, d4 = _cross(_sub(d, c), _sub(a, c)), _cross(_sub(d, c), _sub(b, c))
    return d1 * d2 < 0 and d3 * d4 < 0


def _segment_box_distance(a: Vec, b: Vec, box: Box) -> float:
    corners = ((box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3]))
    if _point_box_distance(a, box) == 0 or _point_box_distance(b, box) == 0:
        return 0.0
    edges = list(zip(corners, corners[1:] + corners[:1], strict=True))
    if any(_segments_cross(a, b, c, d) for c, d in edges):
        return 0.0
    return min(
        _point_box_distance(a, box),
        _point_box_distance(b, box),
        *(_segment_distance(corner, a, b) for corner in corners),
    )


def _circle_box_distance(center: Vec, radius: float, box: Box) -> float:
    near = _point_box_distance(center, box)
    corners = ((box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3]))
    far = max(_norm(_sub(c, center)) for c in corners)
    if near <= radius <= far:
        return 0.0
    return min(abs(near - radius), abs(far - radius))


def _box_gap(a: Box, b: Box) -> float:
    dx = max(b[0] - a[2], 0.0, a[0] - b[2])
    dy = max(b[1] - a[3], 0.0, a[1] - b[3])
    return math.hypot(dx, dy)


_CLAIM = re.compile(
    r"(?:chứng\s+minh|chứng\s+tỏ|giải\s+thích\s+vì\s+sao)\b(.*?)(?=[.?!\n;]|\b[a-e]\)|$)",
    re.IGNORECASE,
)
_CLAIM_POINT = r"([A-Z](?:'|\d)?)"
_CLAIM_LINES = re.compile(
    rf"{_CLAIM_POINT}{_CLAIM_POINT}\s*(?:(?i:vuông\s+góc\s+với)|⊥|\\perp)\s*{_CLAIM_POINT}{_CLAIM_POINT}"
)
_CLAIM_ANGLE = re.compile(
    rf"(?i:góc)\s+{_CLAIM_POINT}{_CLAIM_POINT}{_CLAIM_POINT}\s*(?:=\s*90|(?i:là\s+góc\s+vuông|vuông|bằng\s+90))"
)
_CLAIM_TRIANGLE = re.compile(
    rf"(?i:tam\s+giác)\s+{_CLAIM_POINT}{_CLAIM_POINT}{_CLAIM_POINT}\s+(?i:vuông\s+tại)\s+{_CLAIM_POINT}"
)


def proved_right_angles(stem: str) -> tuple[str, ...]:
    """Right angles the student must prove, as "line:A,B,C,D" (AB ⟂ CD) or "angle:X,V,Y".

    Read only from "Chứng minh / Chứng tỏ ..." clauses, so a right angle the
    construction gives ("Kẻ AH vuông góc với BC") is not listed.
    """
    text = stem.replace("$", " ")
    text = re.sub(
        r"\\(?:widehat|hat|angle)\s*\{\s*([A-Z'0-9 ]+?)\s*\}", r"góc \1", text
    )
    text = re.sub(r"\^\s*\{?\\circ\}?|°", "", text).replace("∠", "góc ")
    claims: list[str] = []
    for clause in (match.group(1) for match in _CLAIM.finditer(text)):
        for a, b, c, d in _CLAIM_LINES.findall(clause):
            claims.append(f"line:{a},{b},{c},{d}")
        for x, v, y in _CLAIM_ANGLE.findall(clause):
            claims.append(f"angle:{x},{v},{y}")
        for p, q, r, vertex in _CLAIM_TRIANGLE.findall(clause):
            others = [name for name in (p, q, r) if name != vertex]
            if len(others) == 2:
                claims.append(f"angle:{others[0]},{vertex},{others[1]}")
    return tuple(dict.fromkeys(claims))


def _hides_marker(
    state: ConstructionState, marker: tuple[str, str, str], claims: tuple[str, ...]
) -> bool:
    """True when a right-angle marker shows something the student has to prove."""
    vertex, na, nb = marker
    points = state.points

    def along(origin: str, toward: str, other: str) -> bool:
        if not all(name in points for name in (origin, toward, other)):
            return False
        d1, d2 = _sub(points[toward], points[origin]), _sub(
            points[other], points[origin]
        )
        return (
            _norm(d1) > _EPS
            and _norm(d2) > _EPS
            and abs(_cross(_unit(d1), _unit(d2))) < 1e-6
        )

    def on_line(name: str, a: str, b: str) -> bool:
        if name in (a, b):
            return True
        return along(a, b, name)

    for claim in claims:
        kind, _, names = claim.partition(":")
        parts = names.split(",")
        if kind == "angle" and len(parts) == 3:
            x, v, y = parts
            if v != vertex:
                continue
            if (along(vertex, na, x) and along(vertex, nb, y)) or (
                along(vertex, na, y) and along(vertex, nb, x)
            ):
                return True
        if kind == "line" and len(parts) == 4:
            a, b, c, d = parts
            meets = on_line(vertex, a, b) and on_line(vertex, c, d)
            arms = (on_line(na, a, b) and on_line(nb, c, d)) or (
                on_line(na, c, d) and on_line(nb, a, b)
            )
            if meets and arms:
                return True
    return False


def layout_plane_figure(
    statements: tuple[str, ...] | list[str],
    width: float = 800.0,
    height: float = 600.0,
    margin: float = 64.0,
    hidden_claims: tuple[str, ...] = (),
) -> PlaneFigureLayout:
    """Solve the construction and map it onto the canvas with readable labels.

    ``hidden_claims`` (from :func:`proved_right_angles`) lists right angles the
    student must prove; their markers are left off so the figure does not give
    the conclusion away.
    """
    state, _ = run_construction(". ".join(statements))

    xs = [p[0] for p in state.points.values()]
    ys = [p[1] for p in state.points.values()]
    for c in state.circles.values():
        xs += [c.center[0] - c.radius, c.center[0] + c.radius]
        ys += [c.center[1] + c.radius]
        ys += [c.center[1] if c.upper_half_only else c.center[1] - c.radius]
    min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
    span_x, span_y = max(max_x - min_x, 1e-6), max(max_y - min_y, 1e-6)
    scale = min((width - 2 * margin) / span_x, (height - 2 * margin) / span_y)
    off_x = (width - scale * (min_x + max_x)) / 2
    off_y = (height + scale * (min_y + max_y)) / 2

    def canvas(p: Vec) -> Vec:
        return (round(off_x + scale * p[0], 2), round(off_y - scale * p[1], 2))

    points = {name: canvas(p) for name, p in state.points.items()}

    # Split requested segments at every named point lying on them.
    pieces: list[tuple[str, str, str]] = []
    seen: set[frozenset[str]] = set()
    for a, b, style in state.pairs:
        pa, pb = state.points[a], state.points[b]
        inner = [
            (n, _dot(_sub(p, pa), _sub(pb, pa)) / _dot(_sub(pb, pa), _sub(pb, pa)))
            for n, p in state.points.items()
            if n not in (a, b) and _between(p, pa, pb)
        ]
        chain = [a] + [n for n, _ in sorted(inner, key=lambda item: item[1])] + [b]
        for u, v in zip(chain, chain[1:], strict=False):
            key = frozenset((u, v))
            if key in seen:
                if style == "solid":
                    pieces = [
                        (x, y, "solid") if frozenset((x, y)) == key else (x, y, s)
                        for x, y, s in pieces
                    ]
                continue
            seen.add(key)
            pieces.append((u, v, style))

    circles: list[tuple[str, tuple[Vec, ...]]] = []
    for circle in state.circles.values():
        count = 72 if circle.upper_half_only else 144
        lo, hi = (0.0, 180.0) if circle.upper_half_only else (0.0, 360.0)
        circles.append(
            (
                circle.key,
                tuple(
                    canvas(
                        _polar(circle.center, circle.radius, lo + (hi - lo) * i / count)
                    )
                    for i in range(count + 1)
                ),
            )
        )

    def neighbor(vertex: str, toward: str) -> str | None:
        pv, pt = state.points[vertex], state.points[toward]
        best, best_d = None, math.inf
        for u, v, _ in pieces:
            if vertex not in (u, v):
                continue
            other = v if u == vertex else u
            po = state.points[other]
            d1, d2 = _sub(po, pv), _sub(pt, pv)
            if _norm(d1) < _EPS or _norm(d2) < _EPS:
                continue
            if (
                abs(_cross(_unit(d1), _unit(d2))) < 1e-6
                and _dot(d1, d2) > 0
                and _norm(d1) < best_d
            ):
                best, best_d = other, _norm(d1)
        return best

    markers: list[tuple[str, str, str]] = []
    for vertex, a, b in state.right_angles:
        na, nb = neighbor(vertex, a), neighbor(vertex, b)
        if na and nb and not _hides_marker(state, (vertex, na, nb), hidden_claims):
            markers.append((vertex, na, nb))

    arcs: list[tuple[str, tuple[Vec, ...]]] = []
    arc_geometry: list[tuple[GivenAngle, tuple[str, tuple[Vec, ...]], float]] = []
    for given in state.angles:
        pv = points[given.vertex]
        t1 = math.atan2(-(points[given.arm1][1] - pv[1]), points[given.arm1][0] - pv[0])
        t2 = math.atan2(-(points[given.arm2][1] - pv[1]), points[given.arm2][0] - pv[0])
        sweep = (t2 - t1) % (2 * math.pi)
        if sweep > math.pi:
            t1, sweep = t2, 2 * math.pi - sweep
        radius = 24.0
        arc = tuple(
            (
                round(pv[0] + radius * math.cos(t1 + sweep * i / 16), 2),
                round(pv[1] - radius * math.sin(t1 + sweep * i / 16), 2),
            )
            for i in range(17)
        )
        arc_key = safe_id(given.target)
        arcs.append((arc_key, arc))
        arc_geometry.append((given, (arc_key, arc), t1 + sweep / 2))

    # Obstacles for label placement.
    seg_lines = [(points[u], points[v]) for u, v, _ in pieces]
    for _, arc in arcs:
        seg_lines.extend(zip(arc, arc[1:], strict=False))
    circle_shapes = [
        (canvas(c.center), c.radius * scale, c.upper_half_only)
        for c in state.circles.values()
    ]
    placed: list[Box] = []

    def clearance(p: Vec, text: str, owner: str | None = None) -> float:
        """Free space (px) around the label's ink box; negative when off canvas."""
        box = _label_box(p, text)
        score = min(
            (_segment_box_distance(a, b, box) for a, b in seg_lines), default=99.0
        )
        for center, radius, upper in circle_shapes:
            if upper and box[1] > center[1] + 2:
                continue
            score = min(score, _circle_box_distance(center, radius, box))
        for name, q in points.items():
            # Keep clear of other points so no label reads as theirs.
            score = min(
                score, _point_box_distance(q, box) - (3 if name == owner else 11)
            )
        score = min(
            score, min((_box_gap(box, other) for other in placed), default=99.0)
        )
        if not (
            4 <= box[0] and box[2] <= width - 4 and 4 <= box[1] and box[3] <= height - 4
        ):
            score -= 100
        # Up to 10 px of free space matters fully; beyond that only as a tie-break.
        return min(score, 10.0) + 0.15 * min(max(score - 10.0, 0.0), 10.0)

    centroid = (
        sum(p[0] for p in points.values()) / len(points),
        sum(p[1] for p in points.values()) / len(points),
    )
    labels: list[CanvasLabel] = []

    def crowding(name: str) -> float:
        p = points[name]
        return min(
            (_norm(_sub(p, q)) for n, q in points.items() if n != name), default=99.0
        )

    # Crowded points choose first, while space around them is still free.
    point_labels: dict[str, CanvasLabel] = {}
    for name in sorted(points, key=crowding):
        p = points[name]
        best, best_score = p, -math.inf
        outward = _sub(p, centroid)
        for i in range(32):
            d = (math.cos(2 * math.pi * i / 32), math.sin(2 * math.pi * i / 32))
            for gap in (4.0, 7.0, 11.0, 16.0, 23.0):
                cand = _add(p, _mul(d, _label_offset(name, d, gap)))
                score = clearance(cand, name, name) - 0.15 * gap
                if _norm(outward) > _EPS:
                    score += 1.0 * _dot(d, _unit(outward))
                if score > best_score:
                    best, best_score = cand, score
        placed.append(_label_box(best, name))
        point_labels[name] = CanvasLabel(
            f"pt_{safe_id(name)}", name, round(best[0], 2), round(best[1], 2), name
        )
    labels.extend(point_labels[name] for name in points)

    lengths_out: list[GivenLength] = []
    for given_length in state.lengths:
        pa, pb = points[given_length.a], points[given_length.b]
        # A bare number next to a split segment reads as the length of one piece.
        named_inside = any(
            _between(p, state.points[given_length.a], state.points[given_length.b])
            for n, p in state.points.items()
            if n not in (given_length.a, given_length.b)
        )
        text = (
            f"{given_length.a}{given_length.b} = {given_length.label}"
            if named_inside
            else given_length.label
        )
        mid = _mul(_add(pa, pb), 0.5)
        direction = _sub(pb, pa)
        if _norm(direction) < _EPS:
            continue
        normal = _rotate(_unit(direction), 90)
        # A segment that leaves a circle (OA from the centre to an outside
        # point) reads best with its label outside; a chord keeps it inside.
        crossed = [
            (center, radius)
            for center, radius, _ in circle_shapes
            if max(_norm(_sub(pa, center)), _norm(_sub(pb, center))) > radius + 2
        ]

        best, best_score = mid, -math.inf
        for sign in (1, -1):
            for gap in (5.0, 9.0, 14.0, 22.0):
                for shift in (0.0, 0.12, -0.12, 0.25, -0.25, 0.35, -0.35):
                    side = _mul(normal, sign)
                    offset = _label_offset(text, side, gap)
                    cand = _add(_add(mid, _mul(direction, shift)), _mul(side, offset))
                    score = (
                        clearance(cand, text)
                        - 0.1 * gap
                        - 4 * abs(shift)
                        - (
                            6.0
                            if any(_norm(_sub(cand, c)) < r for c, r in crossed)
                            else 0.0
                        )
                    )
                    if score > best_score:
                        best, best_score = cand, score
        placed.append(_label_box(best, text))
        binding = (
            f"LEN_{given_length.a}{given_length.b}"
            if given_length.value is not None
            and len(given_length.a) == len(given_length.b) == 1
            else None
        )
        labels.append(
            CanvasLabel(
                f"len_{safe_id(given_length.a)}{safe_id(given_length.b)}",
                text,
                round(best[0], 2),
                round(best[1], 2),
                binding,
            )
        )
        lengths_out.append(given_length)

    for given, (arc_key, _arc), mid_t in arc_geometry:
        pv = points[given.vertex]
        angle_text = f"{_fmt(given.degrees)}°"
        angle_best: Vec | None = None
        best_score = -math.inf
        for dist in (40.0, 46.0, 54.0, 64.0):
            cand = (pv[0] + dist * math.cos(mid_t), pv[1] - dist * math.sin(mid_t))
            score = clearance(cand, angle_text) - 0.05 * dist
            if score > best_score:
                angle_best, best_score = cand, score
        assert angle_best is not None
        placed.append(_label_box(angle_best, angle_text))
        labels.append(
            CanvasLabel(
                f"ang_{arc_key}",
                angle_text,
                round(angle_best[0], 2),
                round(angle_best[1], 2),
                f"ANG_{given.target}",
            )
        )

    for circle_key, text in state.radius_labels:
        circle = state.circles[circle_key]
        radius_best: Vec | None = None
        best_score = -math.inf
        for t in range(20, 360, 20):
            cand = canvas(_polar(circle.center, circle.radius, t))
            out = _unit(_sub(cand, canvas(circle.center)))
            cand = _add(cand, _mul(out, 22 + 4.6 * len(text)))
            score = clearance(cand, text)
            if score > best_score:
                radius_best, best_score = cand, score
        assert radius_best is not None
        placed.append(_label_box(radius_best, text))
        labels.append(
            CanvasLabel(
                f"rad_{safe_id(circle_key)}",
                text,
                round(radius_best[0], 2),
                round(radius_best[1], 2),
                None,
            )
        )

    return PlaneFigureLayout(
        points=points,
        pieces=pieces,
        circles=circles,
        right_markers=markers,
        arcs=arcs,
        labels=labels,
        lengths=lengths_out,
        angles=list(state.angles),
    )


def _angle_at(state: ConstructionState, a: str, v: str, b: str) -> float:
    u, w = _sub(state.points[a], state.points[v]), _sub(
        state.points[b], state.points[v]
    )
    cos = _dot(u, w) / max(_norm(u) * _norm(w), _EPS)
    return math.degrees(math.acos(max(-1.0, min(1.0, cos))))


def construction_measurements(text: str, limit: int = 60) -> str:
    """Exact lengths and angles of the determined part of a construction.

    Points placed by a free choice (a point anywhere on an arc, a secant in some
    direction, a default triangle shape) and everything built from them are left
    out: their measurements belong to the sketch, not to the problem. Symbolic
    figures are reported as multiples of R.
    """
    try:
        state, _ = run_construction(text)
    except ConstructionError:
        return ""
    unit = state.symbol_scale["R"] if state.symbolic else 1.0
    suffix = "R" if state.symbolic else ""
    names = [n for n in state.points if n not in state.free_points]
    if len(names) < 2:
        return ""
    pairs: list[tuple[str, str]] = []
    for a, b, _ in state.pairs:
        if a in names and b in names and (a, b) not in pairs and (b, a) not in pairs:
            pairs.append((a, b))
    if len(names) <= 9:
        for i, a in enumerate(names):
            for b in names[i + 1 :]:
                if (a, b) not in pairs and (b, a) not in pairs:
                    pairs.append((a, b))
    lengths = [
        f"{a}{b} = {_fmt(_norm(_sub(state.points[a], state.points[b])) / unit)}{suffix}"
        for a, b in pairs[:limit]
    ]
    angles: list[str] = []
    for poly in state.polygons:
        if any(v not in names for v in poly):
            continue
        for i, v in enumerate(poly):
            a, b = poly[i - 1], poly[(i + 1) % len(poly)]
            angles.append(f"góc {a}{v}{b} = {_fmt(_angle_at(state, a, v, b))}°")
    for vertex, a, b in state.right_angles:
        if all(n in names for n in (vertex, a, b)):
            angles.append(f"góc {a}{vertex}{b} = 90°")
    for c in state.circles.values():
        if c.key in state.free_circles:
            continue
        lengths.append(f"bán kính ({c.key}) = {_fmt(c.radius / unit)}{suffix}")
    text_out = "Độ dài: " + "; ".join(lengths)
    if angles:
        text_out += ". Góc: " + "; ".join(dict.fromkeys(angles))
    return text_out + "."
