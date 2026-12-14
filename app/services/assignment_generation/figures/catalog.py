"""The figure families and their starting examples, by level.

A family is one kind of drawable figure (a plane construction, a pyramid, a graph...). It
names the ProblemData domains its figures parse to and the examples a slot starts from.
An easy slot starts from a textbook figure; a "Vận dụng"/"Vận dụng cao" slot starts from
the exam-level version of the same configuration (``_HARD_VARIANTS``), so its first draft
is already rich enough and fewer drafts are refused by the complexity gate.

Adding a family: add a ``FigureFamily`` to ``FIGURE_FAMILIES``, its hard examples to
``_HARD_VARIANTS`` and, for a family drawn from a figure description, the description of
each hard example to ``figures.example_ir.EXAMPLE_IR``. The contract tests check that
every example draws and that every hard example reaches its level.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from app.schemas.assignment_generation import Difficulty
from app.services.assignment_generation.text_fold import fold


@dataclass(frozen=True, slots=True)
class FigureFamily:
    """A drawable family: accepted ProblemData domains and parseable examples."""

    name: str
    domains: frozenset[str]
    examples: tuple[str, ...]
    # Extra writing rules for families whose figure text is a multi-step construction.
    guide: str = ""

    @property
    def example(self) -> str:
        """Default parseable sentence for this family."""
        return self.examples[0]


_TANGENT_EXAMPLE = (
    "Cho đường tròn (O; 5 cm) và điểm A nằm ngoài đường tròn sao cho OA = 13 cm. "
    "Kẻ các tiếp tuyến AB, AC với (O) (B, C là các tiếp điểm). "
    "Gọi H là giao điểm của OA và BC. "
    "Kẻ cát tuyến AMN với (O) (M nằm giữa A và N). "
    "Gọi I là trung điểm của MN."
)
_INSCRIBED_EXAMPLE = (
    "Cho tam giác ABC nhọn (AB < AC) nội tiếp đường tròn (O; R). "
    "Các đường cao AD, BE, CF của tam giác ABC cắt nhau tại H. "
    "Kẻ đường kính AK của (O). Gọi M là trung điểm của BC."
)
_SEMICIRCLE_EXAMPLE = (
    "Cho nửa đường tròn (O) đường kính AB = 10 cm. "
    "Lấy điểm C thuộc nửa đường tròn sao cho góc AOC = 60°. "
    "Kẻ CH vuông góc với AB tại H. "
    "Tiếp tuyến tại C của (O) cắt đường thẳng AB tại D."
)
_RIGHT_TRIANGLE_EXAMPLE = (
    "Cho tam giác ABC vuông tại A có AB = 6 cm, AC = 8 cm. "
    "Kẻ đường cao AH của tam giác ABC. "
    "Gọi D, E lần lượt là hình chiếu của H trên AB, AC."
)
_GENERAL_TRIANGLE_EXAMPLE = "Cho tam giác ABC có AB = 6 cm, AC = 8 cm, góc A = 60°."
_QUADRILATERAL_EXAMPLE = (
    "Cho hình bình hành ABCD có AB = 6 cm, AD = 4 cm, góc A = 60°. "
    "Gọi M là trung điểm của CD. "
    "Đường thẳng AM cắt BD tại I."
)
_SIMILAR_EXAMPLE = (
    "Cho tam giác ABC có AB = 6 cm, AC = 9 cm, BC = 10 cm. "
    "Lấy điểm D thuộc cạnh AB sao cho AD = 4 cm. "
    "Qua D kẻ đường thẳng song song với BC, cắt AC tại E."
)

_CYLINDER_EXAMPLE = "Cho hình trụ có bán kính đáy r = 3 cm và chiều cao h = 5 cm."
_CONE_EXAMPLE = "Cho hình nón có bán kính đáy r = 3 cm và chiều cao h = 4 cm."
_SPHERE_EXAMPLE = "Cho hình cầu có bán kính R = 5 cm."
_CONE_IN_CYLINDER_EXAMPLE = (
    "Một khối gỗ hình trụ có bán kính đáy r = 6 cm và chiều cao h = 8 cm. "
    "Người ta khoét bên trong khối gỗ một hình nón có cùng đáy và cùng chiều cao với hình trụ."
)
_SPHERE_IN_CYLINDER_EXAMPLE = (
    "Một quả bóng hình cầu có bán kính R = 6 cm được đặt vừa khít trong một hộp hình trụ "
    "(quả bóng tiếp xúc với hai đáy và mặt xung quanh của hộp)."
)
_CYLINDER_CONE_EXAMPLE = (
    "Một tháp nước gồm phần thân là hình trụ có bán kính đáy r = 3 m, chiều cao h = 8 m và "
    "phần mái là hình nón có cùng bán kính đáy, chiều cao 4 m đặt trên hình trụ."
)
_CONE_HEMISPHERE_EXAMPLE = (
    "Một chiếc kem ốc quế gồm phần vỏ là hình nón có bán kính đáy r = 3 cm, chiều cao h = 12 cm "
    "và phần kem phía trên là nửa hình cầu có cùng bán kính."
)
_FUNNEL_RING_EXAMPLE = (
    "Một chiếc phễu gồm phần trên là hình trụ có bán kính đáy r = 3 cm, chiều cao 5 cm và phần "
    "dưới là hình nón có cùng bán kính đáy, chiều cao 4 cm, đỉnh nón chúc xuống dưới. Miệng phễu "
    "được gắn một vành trụ có bán kính ngoài 4 cm, bán kính trong 3 cm, chiều cao 2 cm, mép trên "
    "của vành trùng với miệng phễu."
)
_RECAST_EXAMPLE = (
    "Một quả cầu kim loại đặc bán kính R = 6 cm được nung chảy hoàn toàn rồi đúc thành một khối "
    "trụ đặc có bán kính đáy 4 cm (thể tích không đổi). Miệng trên của khối trụ được gắn một vành "
    "trụ có bán kính ngoài 5 cm, bán kính trong 4 cm, chiều cao 1 cm, mép trên trùng với mặt trên."
)
_CAPSULE_EXAMPLE = (
    "Một bồn chứa xăng gồm phần giữa là hình trụ có bán kính đáy r = 1 m, chiều dài 4 m và hai "
    "đầu là hai nửa hình cầu có cùng bán kính."
)

# Vận dụng / vận dụng cao: the same configurations grown into exam-style figures (grade 9
# "tuyển sinh vào 10" level) and, for grades 10-12, richer solids. Every one parses, draws, and
# a hard slot starts from a hard sample instead of the bare textbook illustration.
_SOLID_EXAMPLE = (
    "Cho hình chóp S.ABCD có đáy ABCD là hình vuông cạnh AB = 4 cm, "
    "SA vuông góc với đáy và SA = 3 cm."
)
_SOLID_HARD_EXAMPLE = _SOLID_EXAMPLE + (
    " Gọi O là tâm đáy, M là trung điểm của SC, H là hình chiếu vuông góc của A trên SB."
)
_PRISM_EXAMPLE = (
    "Cho hình lăng trụ đứng ABC.A'B'C' có AB = 3 cm, AC = 4 cm, BC = 5 cm, AA' = 6 cm."
)
_PRISM_HARD_EXAMPLE = (
    "Cho hình lăng trụ đứng ABC.A'B'C' có đáy ABC là tam giác vuông tại A, AB = 3 cm, "
    "AC = 4 cm, AA' = 6 cm. Gọi M là trung điểm của BC, G là trọng tâm tam giác A'B'C', "
    "H là hình chiếu vuông góc của A trên A'M."
)
_COORDINATE_EXAMPLE = "Trong mặt phẳng Oxy, cho các điểm A(1; 2), B(4; 6), C(5; 1)."
_SPACE_EXAMPLE = (
    "Trong không gian Oxyz, cho các điểm A(1; 0; 2), B(0; 3; 1), C(2; 1; 0)."
)
_SPACE_HARD_EXAMPLE = (
    "Trong không gian Oxyz, cho tam giác ABC có A(1; 0; 2), B(0; 3; 1), C(2; 1; 0), "
    "điểm D(3; 2; 4) và mặt phẳng (P): x + y + z - 6 = 0."
)
_SPHERE_PLANE_HARD_EXAMPLE = (
    "Trong không gian Oxyz, cho mặt cầu (S) tâm I(1; 2; 2) bán kính 3, mặt phẳng "
    "(P): 2x + y - 2z + 9 = 0, điểm M(0; 1; 4) và đường thẳng d đi qua A(3; 0; 1) có vectơ "
    "chỉ phương u = (1; -1; 2)."
)
_COORDINATE_HARD_EXAMPLE = (
    "Trong mặt phẳng Oxy, cho tam giác ABC có A(1; 4), B(-3; -2), C(5; 0), đường thẳng "
    "d: x + 2y - 3 = 0 và đường tròn (C) tâm I(1; 1) bán kính 2."
)
_SPHERE_PLANE_EXAMPLE = (
    "Trong không gian Oxyz, cho mặt cầu (S) tâm I(1; 2; 2) bán kính 3 "
    "và mặt phẳng (P): 2x + y - 2z + 9 = 0."
)
_AREA_EXAMPLE = (
    "Hình phẳng giới hạn bởi parabol y = x^2 và đường thẳng y = x + 2 được tô đậm."
)
_REGION_EXAMPLE = "Cho miền nghiệm của bất phương trình x + 2y ≤ 4."
_VARIATION_EXAMPLE = "Cho hàm số y = x^2 - 2x + 1 có bảng biến thiên."

_HARD_VARIANTS: dict[str, str] = {
    _CYLINDER_EXAMPLE: _CONE_IN_CYLINDER_EXAMPLE,
    _CONE_EXAMPLE: _CONE_HEMISPHERE_EXAMPLE,
    _SPHERE_EXAMPLE: _SPHERE_IN_CYLINDER_EXAMPLE,
    _SOLID_EXAMPLE: _SOLID_HARD_EXAMPLE,
    _PRISM_EXAMPLE: _PRISM_HARD_EXAMPLE,
    _COORDINATE_EXAMPLE: _COORDINATE_HARD_EXAMPLE,
    _SPACE_EXAMPLE: _SPACE_HARD_EXAMPLE,
    _SPHERE_PLANE_EXAMPLE: _SPHERE_PLANE_HARD_EXAMPLE,
    _REGION_EXAMPLE: "Cho miền nghiệm của hệ bất phương trình x + y ≤ 6, 2x + y ≤ 8, x ≥ 0, y ≥ 0.",
    _VARIATION_EXAMPLE: "Cho hàm số y = x^3 - 3x + 1 có bảng biến thiên.",
    "Cho hàm số y = x^3 - 3x + 1.": "Cho hàm số y = x^3 - 3x^2 + 2.",
    _TANGENT_EXAMPLE: (
        "Cho đường tròn (O; 3 cm) và điểm A nằm ngoài đường tròn sao cho OA = 5 cm. "
        "Kẻ các tiếp tuyến AB, AC với (O) (B, C là các tiếp điểm). "
        "Gọi H là giao điểm của OA và BC. "
        "Kẻ cát tuyến AMN với (O) (M nằm giữa A và N). "
        "Gọi I là trung điểm của MN. Kẻ đường kính BD của (O)."
    ),
    _INSCRIBED_EXAMPLE: (
        "Cho tam giác ABC nhọn (AB < AC) nội tiếp đường tròn (O; R). "
        "Các đường cao AD, BE, CF của tam giác ABC cắt nhau tại H. "
        "Kẻ đường kính AK của (O). Gọi M là trung điểm của BC. Nối BK, CK."
    ),
    _SEMICIRCLE_EXAMPLE: (
        "Cho nửa đường tròn (O) đường kính AB = 10 cm. "
        "Lấy điểm C thuộc nửa đường tròn sao cho góc AOC = 60°. "
        "Kẻ CH vuông góc với AB tại H. "
        "Tiếp tuyến tại C của (O) cắt đường thẳng AB tại D. "
        "Gọi M là trung điểm của AC. Gọi I là giao điểm của OM và CH."
    ),
    _RIGHT_TRIANGLE_EXAMPLE: (
        "Cho tam giác ABC vuông tại A có AB = 6 cm, AC = 8 cm. "
        "Kẻ đường cao AH của tam giác ABC. "
        "Gọi D, E lần lượt là hình chiếu của H trên AB, AC. "
        "Vẽ đường tròn (I) đường kính AH. Gọi M là trung điểm của BC. "
        "Gọi K là giao điểm của AM và DE."
    ),
    _QUADRILATERAL_EXAMPLE: (
        "Cho hình chữ nhật ABCD có AB = 8 cm, BC = 6 cm. "
        "Kẻ AH vuông góc với BD tại H. Gọi M là trung điểm của CD. "
        "Đường thẳng AM cắt BD tại I. "
        "Qua H kẻ đường thẳng song song với AB, cắt AD tại E."
    ),
    _GENERAL_TRIANGLE_EXAMPLE: (
        _GENERAL_TRIANGLE_EXAMPLE
        + " Kẻ đường cao AH của tam giác ABC. Gọi M là trung điểm của BC."
        " Tia phân giác của góc BAC cắt BC tại D."
        " Qua D kẻ đường thẳng song song với AB, cắt AC tại E."
    ),
    _SIMILAR_EXAMPLE: (
        "Cho tam giác ABC có AB = 6 cm, AC = 9 cm, BC = 10 cm. "
        "Lấy điểm D thuộc cạnh AB sao cho AD = 4 cm. "
        "Qua D kẻ đường thẳng song song với BC, cắt AC tại E. "
        "Tia phân giác của góc BAC cắt BC tại K. Gọi I là giao điểm của AK và DE."
    ),
}

PLANE_GEOMETRY_GUIDE = """figure_source là các câu dựng hình nối tiếp nhau, mỗi câu kết thúc bằng dấu chấm và
đúng MỘT mẫu dưới đây (đổi tên điểm, số liệu tùy ý; điểm phải được dựng trước khi dùng):
- Cho đường tròn (O; 5 cm). | Cho đường tròn (O; R). | Cho (nửa) đường tròn (O) đường kính AB = 10 cm.
- Cho tam giác ABC có AB = 6 cm, AC = 8 cm, góc A = 60°. | Cho tam giác ABC vuông tại A có AB = 6 cm, AC = 8 cm.
- Cho tam giác ABC cân tại A có AB = AC = 5 cm, BC = 6 cm. | Cho tam giác ABC đều cạnh 6 cm.
- Cho tam giác ABC nhọn (AB < AC) nội tiếp đường tròn (O; R).
- Cho hình vuông ABCD cạnh 4 cm. | hình chữ nhật ABCD có AB = 6 cm, BC = 4 cm. | hình bình hành ABCD có AB = 6 cm, AD = 4 cm, góc A = 60°. | tứ giác ABCD nội tiếp đường tròn (O).
- Lấy điểm A nằm ngoài (O) sao cho OA = 13 cm. | Lấy điểm M thuộc (O) sao cho góc AOM = 60°. | Lấy điểm M thuộc cung nhỏ BC. | Cho dây BC = 8 cm của (O).
- Lấy điểm D thuộc cạnh AB sao cho AD = 4 cm. | Trên tia đối của tia BA lấy điểm D sao cho BD = 3 cm.
- Kẻ các tiếp tuyến AB, AC với (O) (B, C là các tiếp điểm). | Kẻ cát tuyến AMN với (O) (M nằm giữa A và N).
- Tiếp tuyến tại M của (O) cắt AB, AC lần lượt tại E, F. | Tiếp tuyến tại B và C của (O) cắt nhau tại A.
- Kẻ đường cao AH của tam giác ABC. | Các đường cao AD, BE, CF của tam giác ABC cắt nhau tại H. | Kẻ CH vuông góc với AB tại H.
- Gọi D, E lần lượt là hình chiếu của H trên AB, AC. | Gọi M là trung điểm của BC. | Kẻ đường kính AK của (O).
- Gọi H là giao điểm của OA và BC. | Đường thẳng AO cắt (O) tại D và E (D nằm giữa A và O). | AD cắt (O) tại điểm thứ hai E.
- Qua D kẻ đường thẳng song song với BC, cắt AC tại E. | Qua H kẻ đường thẳng vuông góc với OA, cắt (O) tại M và N.
- Tia phân giác của góc BAC cắt BC tại D. | Gọi H là trực tâm của tam giác ABC. | Vẽ đường tròn (I) đường kính BC. | Nối BD, CE.
Mọi độ dài/góc cần cho lời giải phải xuất hiện trong figure_source (hình sẽ ghi các số này).
Không viết câu hỏi, không viết "Chứng minh", không dùng LaTeX hay ký hiệu $."""

_PARABOLA_EXAMPLE = "Cho parabol (P): y = x^2 - 4x + 3."
_CUBIC_EXAMPLE = "Cho hàm số y = x^3 - 3x + 1."
_RATIONAL_EXAMPLE = "Cho hàm số y = (2x + 1)/(x - 1)."
_TRIG_EXAMPLE = "Cho hàm số y = 2sin(x) + 1."
_LOG_EXAMPLE = "Cho hàm số y = log(x, 2)."

# Examples written for families drawn from a structured description (figure_ir): their
# wording alone need not match a template.
DESCRIBED_ONLY_EXAMPLES = frozenset({_SPHERE_PLANE_EXAMPLE})


def hard_variant(example: str) -> str:
    """The exam-level version of an example ("Vận dụng" and above), or the example itself.

    Args:
        example: One of a family's examples.

    Returns:
        The richer configuration a hard slot starts from.
    """
    return _HARD_VARIANTS.get(example, example)


FIGURE_FAMILIES: dict[str, FigureFamily] = {
    family.name: family
    for family in (
        FigureFamily(
            "variation_table",
            frozenset({"math.variation_table"}),
            (_VARIATION_EXAMPLE,),
        ),
        FigureFamily(
            "sign_table",
            frozenset({"math.sign_table", "math.rational_sign"}),
            ("Cho tam thức f(x) = x^2 - 5x + 6 có bảng xét dấu.",),
        ),
        FigureFamily(
            "function_graph",
            frozenset(
                {
                    "math.function_graph",
                    "math.extended_graph",
                    "math.piecewise_graph",
                    "math.figure_ir",
                }
            ),
            (
                _PARABOLA_EXAMPLE,
                _CUBIC_EXAMPLE,
                _RATIONAL_EXAMPLE,
                _TRIG_EXAMPLE,
                _LOG_EXAMPLE,
                _AREA_EXAMPLE,
            ),
        ),
        FigureFamily(
            "solid_geometry",
            frozenset(
                {
                    "math.arbitrary_section",
                    "math.figure_ir",
                }
            ),
            (_SOLID_EXAMPLE, _PRISM_EXAMPLE),
        ),
        # Grade 12 Oxyz: points, vectors, planes, lines and spheres (drawn from figure_ir).
        FigureFamily(
            "coordinate_space",
            frozenset({"math.figure_ir"}),
            (_SPACE_EXAMPLE, _SPHERE_PLANE_EXAMPLE),
        ),
        FigureFamily(
            "coordinate_plane",
            frozenset(
                {
                    "math.line_circle",
                    "math.conic",
                    "math.transformed_conic",
                    "math.figure_ir",
                }
            ),
            (_COORDINATE_EXAMPLE,),
        ),
        FigureFamily(
            "linear_region",
            frozenset({"math.linear_region", "math.linear_system"}),
            (_REGION_EXAMPLE,),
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
            frozenset({"math.geometry2d", "math.plane_construction"}),
            ("Cho tam giác ABC có AB = 5 cm, AC = 7 cm và góc A = 60 độ.",),
        ),
        # Grade 9 "Hình trụ, hình nón, hình cầu": the template draws an illustration without
        # dimensions, so the stem states the data and the figure supports it (scaffold role).
        FigureFamily(
            "round_solid",
            frozenset({"math.round_schematic", "math.figure_ir"}),
            (_CYLINDER_EXAMPLE, _CONE_EXAMPLE, _SPHERE_EXAMPLE),
        ),
        FigureFamily(
            "plane_geometry",
            frozenset({"math.plane_construction", "math.geometry2d"}),
            (
                _TANGENT_EXAMPLE,
                _INSCRIBED_EXAMPLE,
                _SEMICIRCLE_EXAMPLE,
                _RIGHT_TRIANGLE_EXAMPLE,
                _QUADRILATERAL_EXAMPLE,
                _SIMILAR_EXAMPLE,
                _GENERAL_TRIANGLE_EXAMPLE,
            ),
            PLANE_GEOMETRY_GUIDE,
        ),
    )
}

_GRAPH_EXAMPLE_RULES: tuple[tuple[str, str], ...] = (
    (r"tich\s+phan|dien\s+tich|tron\s+xoay", _AREA_EXAMPLE),
    (r"luong\s+giac|\bsin\b|\bcos\b", _TRIG_EXAMPLE),
    (r"\bmu\b|logar|logarit|\bln\b", _LOG_EXAMPLE),
    (r"tiem\s+can|phan\s+thuc", _RATIONAL_EXAMPLE),
    (r"bac\s+ba", _CUBIC_EXAMPLE),
)


_PLANE_EXAMPLE_RULES: tuple[tuple[str, str], ...] = (
    # Grade 10 triangle relations (sine and cosine rules): a triangle given by two sides
    # and the included angle, before the right-triangle and circle configurations.
    (
        r"dinh\s+(?:li|ly)\s+(?:sin|co\s*-?\s*sin)|giai\s+tam\s+giac|"
        r"he\s+thuc\s+luong\s+trong\s+tam\s+giac(?!\s+vuong)",
        _GENERAL_TRIANGLE_EXAMPLE,
    ),
    (r"nua\s+duong\s+tron", _SEMICIRCLE_EXAMPLE),
    (r"tiep\s+tuyen|cat\s+tuyen|vi\s+tri\s+tuong\s+doi", _TANGENT_EXAMPLE),
    (
        r"noi\s+tiep|ngoai\s+tiep|goc\s+o\s+tam|cung|truc\s+tam|duong\s+tron",
        _INSCRIBED_EXAMPLE,
    ),
    (
        r"he\s+thuc|luong\s+giac|tam\s+giac\s+vuong|pythagore|py-?ta-?go",
        _RIGHT_TRIANGLE_EXAMPLE,
    ),
    (r"dong\s+dang|thales|ta-?let|song\s+song|phan\s+giac", _SIMILAR_EXAMPLE),
    (
        r"binh\s+hanh|chu\s+nhat|hinh\s+thoi|hinh\s+vuong|thang|tu\s+giac",
        _QUADRILATERAL_EXAMPLE,
    ),
)


# A slot topic this generic ("Ôn tập chương", "Đề kiểm tra") says nothing about the figure:
# the request's chapter decides instead.
GENERIC_TOPIC_ASCII = re.compile(
    r"\bon\s+tap|\btong\s+hop|\bkiem\s+tra|\bde\s+thi|\bcuoi\s+(?:ky|ki|nam)|\bgiua\s+(?:ky|ki)|"
    r"^\s*(?:chuong|bai|phan)\s+[\divxlc]+\s*$"
)

# Plane-geometry starts for a topic that names no configuration: no circle.
_PLANE_NO_CIRCLE_EXAMPLES = (
    _RIGHT_TRIANGLE_EXAMPLE,
    _SIMILAR_EXAMPLE,
    _QUADRILATERAL_EXAMPLE,
    _GENERAL_TRIANGLE_EXAMPLE,
)


def _matching_examples(family: FigureFamily, topic: str) -> list[str]:
    """Examples that fit the topic, best first; never empty."""
    folded = fold(topic)
    if family.name == "number_line":
        if re.search(r"giao|hop|hieu|phan\s+bu", folded):
            return [family.examples[2]]
        if re.search(r"vo\s+han|tia|nua\s+khoang", folded):
            return [family.examples[1]]
        return [family.example]
    if family.name == "round_solid":
        order = [
            example
            for pattern, example in zip(
                (r"tru", r"non", r"cau"), family.examples, strict=True
            )
            if re.search(pattern, folded)
        ]
        return order or list(family.examples)
    if family.name == "venn_diagram":
        return [
            (
                family.examples[1]
                if re.search(r"3\s+tap|ba\s+tap", folded)
                else family.example
            )
        ]
    rules = (
        _PLANE_EXAMPLE_RULES
        if family.name == "plane_geometry"
        else _GRAPH_EXAMPLE_RULES if family.name == "function_graph" else ()
    )
    matched: list[str] = []
    for pattern, example in rules:
        if re.search(pattern, folded) and example not in matched:
            matched.append(example)
    if not matched and family.name == "plane_geometry":
        # The topic names no configuration: a circle (tangents, inscribed angles) is a
        # chapter of its own, so start from a triangle or quadrilateral figure instead.
        return list(_PLANE_NO_CIRCLE_EXAMPLES)
    return matched or [family.example]


def example_topic(topic: str, chapter: str | None) -> str:
    """Choose the text a figure example is matched against.

    A generic slot topic ("Ôn tập chương 3", "Kiểm tra giữa kì") says nothing about the
    figure, so the chapter decides, as ``_slot_family`` does for the family.

    Args:
        topic: Topic of the slot.
        chapter: Chapter of the request, or None when the request names none.

    Returns:
        ``chapter`` when the topic is generic and a chapter is given, else ``topic``.
    """
    if chapter and GENERIC_TOPIC_ASCII.search(fold(topic)):
        return chapter
    return topic


# Hard right-triangle figures that stay before the circle chapters (grade 9 "Hệ thức lượng").
_RIGHT_TRIANGLE_HARD_NO_CIRCLE = (
    "Cho tam giác ABC vuông tại A có AB = 6 cm, AC = 8 cm. "
    "Kẻ đường cao AH của tam giác ABC. "
    "Tia phân giác của góc BAC cắt BC tại D. Gọi M là trung điểm của BC. "
    "Qua H kẻ đường thẳng song song với AB, cắt AC tại E."
)


def pick_example(
    family: FigureFamily,
    topic: str,
    variant: int = 0,
    difficulty: Difficulty | None = None,
    forbid: Callable[[str], bool] | None = None,
) -> str:
    """Choose a parseable figure-source example that matches the topic.

    ``variant`` rotates through the examples that fit the topic, so several figure
    questions on one topic (or a retry after a failed figure) start from different
    configurations instead of the same picture. A hard slot gets the exam-level
    version of the configuration, so its first draft is already hard enough.
    """
    hard = difficulty in (Difficulty.HARD, Difficulty.VERY_HARD)
    if hard and family.name == "round_solid":
        # Vận dụng: a composite solid (khoét, ghép, đặt vừa khít) instead of one bare solid.
        composites = _matching_composites(topic)
        return composites[variant % len(composites)]
    examples = _matching_examples(family, topic)
    if forbid is not None:
        # Only configurations of the chapter being tested and the chapters before it.
        allowed = [example for example in examples if not forbid(example)]
        examples = allowed or [_RIGHT_TRIANGLE_EXAMPLE]
    example = examples[variant % len(examples)]
    if hard:
        harder = hard_variant(example)
        if forbid is not None and forbid(harder):
            harder = (
                _RIGHT_TRIANGLE_HARD_NO_CIRCLE
                if example == _RIGHT_TRIANGLE_EXAMPLE
                and not forbid(_RIGHT_TRIANGLE_HARD_NO_CIRCLE)
                else example
            )
        return harder
    return example


_ROUND_COMPOSITES: tuple[tuple[str, str], ...] = (
    (r"tru.*non|non.*tru|khoet", _CONE_IN_CYLINDER_EXAMPLE),
    (r"cau", _SPHERE_IN_CYLINDER_EXAMPLE),
    (r"non", _CONE_HEMISPHERE_EXAMPLE),
    (r"tru", _CYLINDER_CONE_EXAMPLE),
    (r"tru.*non|non.*tru|vanh|pheu", _FUNNEL_RING_EXAMPLE),
    (r"cau.*tru|nung|duc|the tich", _RECAST_EXAMPLE),
    (r"tru|cau", _CAPSULE_EXAMPLE),
)


def _matching_composites(topic: str) -> list[str]:
    """Composite round solids, those whose solids the topic names first."""
    folded = fold(topic)
    matched = [
        example for pattern, example in _ROUND_COMPOSITES if re.search(pattern, folded)
    ]
    rest = [example for _, example in _ROUND_COMPOSITES if example not in matched]
    return matched + rest
