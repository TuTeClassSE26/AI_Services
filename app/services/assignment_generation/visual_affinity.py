"""Choose which blueprint slots carry their data in a generated figure."""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum

from app.schemas.assignment_generation import QuestionBlueprint, VisualRole

MIN_VISUAL_SHARE = 0.1
MAX_VISUAL_SHARE = 0.3
MIN_VISUAL_GRADE = 6


class VisualAffinity(StrEnum):
    """How strongly a topic depends on reading a figure."""

    NONE = "none"
    OPTIONAL = "optional"
    REQUIRED = "required"


@dataclass(frozen=True, slots=True)
class FigureFamily:
    """A drawable family: accepted ProblemData domains and parseable examples."""

    name: str
    domains: frozenset[str]
    examples: tuple[str, ...]

    @property
    def example(self) -> str:
        """Default parseable sentence for this family."""
        return self.examples[0]


_PARABOLA_EXAMPLE = "Cho parabol (P): y = x^2 - 4x + 3."
_CUBIC_EXAMPLE = "Cho hàm số y = x^3 - 3x + 1."
_RATIONAL_EXAMPLE = "Cho hàm số y = (2x + 1)/(x - 1)."
_TRIG_EXAMPLE = "Cho hàm số y = 2sin(x) + 1."
_LOG_EXAMPLE = "Cho hàm số y = log(x, 2)."

FIGURE_FAMILIES: dict[str, FigureFamily] = {
    family.name: family
    for family in (
        FigureFamily(
            "variation_table",
            frozenset({"math.variation_table"}),
            ("Cho hàm số y = x^2 - 2x + 1 có bảng biến thiên.",),
        ),
        FigureFamily(
            "sign_table",
            frozenset({"math.sign_table", "math.rational_sign"}),
            ("Cho tam thức f(x) = x^2 - 5x + 6 có bảng xét dấu.",),
        ),
        FigureFamily(
            "function_graph",
            frozenset(
                {"math.function_graph", "math.extended_graph", "math.piecewise_graph"}
            ),
            (
                _PARABOLA_EXAMPLE,
                _CUBIC_EXAMPLE,
                _RATIONAL_EXAMPLE,
                _TRIG_EXAMPLE,
                _LOG_EXAMPLE,
            ),
        ),
        FigureFamily(
            "solid_geometry",
            frozenset(
                {
                    "math.solid_geometry",
                    "math.spatial_relations",
                    "math.tetrahedron_section",
                    "math.arbitrary_section",
                }
            ),
            (
                "Cho hình chóp S.ABCD có đáy ABCD là hình vuông cạnh AB = 4 cm, "
                "SA vuông góc với đáy và SA = 3 cm.",
            ),
        ),
        FigureFamily(
            "coordinate_plane",
            frozenset(
                {
                    "math.coordinate_plane",
                    "math.vector_coordinate",
                    "math.line_circle",
                    "math.conic",
                    "math.transformed_conic",
                }
            ),
            ("Trong mặt phẳng Oxy, cho các điểm A(1; 2), B(4; 6), C(5; 1).",),
        ),
        FigureFamily(
            "linear_region",
            frozenset({"math.linear_region", "math.linear_system"}),
            ("Cho miền nghiệm của bất phương trình x + 2y ≤ 4.",),
        ),
        FigureFamily(
            "number_line",
            frozenset({"math.number_line"}),
            (
                "Biểu diễn tập hợp [-2; 3) trên trục số.",
                "Biểu diễn khoảng (-∞; 3] trên trục số.",
                "Cho A = [-2; 3), B = (1; 5]. Biểu diễn A∩B trên trục số.",
            ),
        ),
        FigureFamily(
            "venn_diagram",
            frozenset({"math.venn"}),
            (
                "Sơ đồ Venn gồm 2 tập hợp A, B; tô vùng A∩B.",
                "Sơ đồ Venn gồm 3 tập hợp A, B, C; tô vùng A∩B∩C.",
            ),
        ),
        FigureFamily(
            "venn_cardinality",
            frozenset({"math.venn_cardinality"}),
            ("Sơ đồ Venn hai tập hợp: |U|=42, |A|=23, |B|=19, |A∩B|=8.",),
        ),
        FigureFamily(
            "general_triangle",
            frozenset({"math.geometry2d"}),
            ("Cho tam giác ABC có AB = 5 cm, AC = 7 cm và góc A = 60 độ.",),
        ),
    )
}

_REQUIRED_RULES_ASCII: tuple[tuple[str, str], ...] = (
    (r"bang\s+bien\s+thien", "variation_table"),
    (r"bang\s+xet\s+dau", "sign_table"),
    (r"do\s+thi", "function_graph"),
)

_OPTIONAL_RULES_ASCII: tuple[tuple[str, str], ...] = (
    (
        r"hinh\s+chop|lang\s+tru|tu\s+dien|hinh\s+hop|hinh\s+lap\s+phuong",
        "solid_geometry",
    ),
    (r"mien\s+nghiem|bat\s+phuong\s+trinh\s+bac\s+nhat\s+hai\s+an", "linear_region"),
    (
        r"\boxy\b|mat\s+phang\s+toa\s+do|toa\s+do\s+(?:cua\s+)?(?:diem|vect)",
        "coordinate_plane",
    ),
    (r"so\s+phan\s+tu|luc\s+luong\s+tap\s+hop", "venn_cardinality"),
    (r"so\s+do\s+venn|bieu\s+do\s+venn", "venn_diagram"),
    (r"truc\s+so|nua\s+khoang|tap\s+hop\s+so|cac\s+khoang", "number_line"),
    (r"parabol|ham\s+so\s+bac\s+hai", "function_graph"),
    (
        r"giai\s+tam\s+giac|he\s+thuc\s+luong|dinh\s+li\s+sin|dinh\s+li\s+cosin",
        "general_triangle",
    ),
)

_READ_FROM_FIGURE_ASCII = re.compile(
    r"(?:dua\s+(?:vao|tren)|quan\s+sat|nhin\s+vao|doc|chi\s+ra)[^.;]{0,40}?"
    r"(?:hinh|do\s+thi|bang)"
)

_GRAPH_EXAMPLE_RULES: tuple[tuple[str, str], ...] = (
    (r"luong\s+giac|\bsin\b|\bcos\b", _TRIG_EXAMPLE),
    (r"\bmu\b|logar|logarit|\bln\b", _LOG_EXAMPLE),
    (r"tiem\s+can|phan\s+thuc", _RATIONAL_EXAMPLE),
    (r"bac\s+ba", _CUBIC_EXAMPLE),
)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).casefold()


def _ascii(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _folded(text: str) -> str:
    return _ascii(_normalize(text)).casefold()


def is_math_subject(subject: str) -> bool:
    """Figures are drawn only by the math templates."""
    folded = _folded(subject)
    return bool(re.search(r"\btoan\b|\bmath", folded))


def classify_topic(topic: str) -> tuple[VisualAffinity, str | None]:
    """Score one slot topic and name the figure family it would use."""
    folded = _folded(topic)
    for pattern, family in _REQUIRED_RULES_ASCII:
        if re.search(pattern, folded):
            return VisualAffinity.REQUIRED, family
    skip_plane = bool(re.search(r"\boxyz\b", folded))
    optional_family = next(
        (
            family
            for pattern, family in _OPTIONAL_RULES_ASCII
            if not (skip_plane and family == "coordinate_plane")
            and re.search(pattern, folded)
        ),
        None,
    )
    if optional_family is None:
        return VisualAffinity.NONE, None
    if _READ_FROM_FIGURE_ASCII.search(folded):
        return VisualAffinity.REQUIRED, optional_family
    return VisualAffinity.OPTIONAL, optional_family


def pick_example(family: FigureFamily, topic: str) -> str:
    """Choose a parseable figure-source example that matches the topic."""
    folded = _folded(topic)
    if family.name == "number_line":
        if re.search(r"giao|hop|hieu|phan\s+bu", folded):
            return family.examples[2]
        if re.search(r"vo\s+han|tia|nua\s+khoang", folded):
            return family.examples[1]
        return family.example
    if family.name == "venn_diagram":
        return (
            family.examples[1]
            if re.search(r"3\s+tap|ba\s+tap", folded)
            else family.example
        )
    if family.name != "function_graph":
        return family.example
    for pattern, example in _GRAPH_EXAMPLE_RULES:
        if re.search(pattern, folded):
            return example
    return family.example


def visual_quota(question_count: int) -> tuple[int, int]:
    """Return the (minimum, maximum) number of figure-carrying questions."""
    if question_count <= 0:
        return 0, 0
    minimum = math.ceil(question_count * MIN_VISUAL_SHARE)
    maximum = max(1, math.floor(question_count * MAX_VISUAL_SHARE))
    return min(minimum, maximum), maximum


def _spread_by_topic(slots: list[QuestionBlueprint]) -> list[QuestionBlueprint]:
    groups: dict[str, list[QuestionBlueprint]] = {}
    for slot in sorted(slots, key=lambda item: item.sequence):
        groups.setdefault(_normalize(slot.topic), []).append(slot)
    ordered: list[QuestionBlueprint] = []
    queues = list(groups.values())
    while any(queues):
        for queue in queues:
            if queue:
                ordered.append(queue.pop(0))
    return ordered


def assign_visual_roles(
    slots: list[QuestionBlueprint],
    subject: str,
    grade: int | None = None,
) -> list[QuestionBlueprint]:
    """Mark between 10% and 30% of slots as figure-carrying when topics allow it."""
    if not slots or not is_math_subject(subject):
        return slots
    if grade is not None and grade < MIN_VISUAL_GRADE:
        return slots
    minimum, maximum = visual_quota(len(slots))
    families: dict[int, str] = {}
    required: list[QuestionBlueprint] = []
    optional: list[QuestionBlueprint] = []
    for slot in slots:
        affinity, family = classify_topic(slot.topic)
        if family is None or family not in FIGURE_FAMILIES:
            continue
        families[slot.sequence] = family
        if affinity == VisualAffinity.REQUIRED:
            required.append(slot)
        elif affinity == VisualAffinity.OPTIONAL:
            optional.append(slot)

    picked = _spread_by_topic(required)[:maximum]
    if len(picked) < minimum:
        picked.extend(_spread_by_topic(optional)[: minimum - len(picked)])
    chosen = {slot.sequence for slot in picked}

    return [
        (
            slot.model_copy(
                update={
                    "visual_role": VisualRole.DATA,
                    "visual_family": families[slot.sequence],
                    "requires_visual": True,
                }
            )
            if slot.sequence in chosen
            else slot
        )
        for slot in slots
    ]
