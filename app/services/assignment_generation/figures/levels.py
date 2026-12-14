"""How much a figure and its question must carry at each level, for every family and grade.

One table for every family: a level asks for a minimum number of construction elements
(``steps``) of a minimum number of distinct kinds (``kinds``), counted by
``figures.complexity``. The same numbers are told to the model and checked in code, so the
prompt and the gate never disagree. Lower secondary grades ask for less
(``GradeProfile.relief``). Families whose difficulty lies in the question, not in the
drawing (graphs, tables, number lines, Venn diagrams), have no target.

The question-kind rules say what a hard item looks like as a multiple-choice, true/false or
essay item: "Vận dụng cao" is a property of the reasoning, not of the item type.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas.assignment_generation import Difficulty, QuestionKind
from app.services.assignment_generation.curriculum.profile import grade_profile


@dataclass(frozen=True, slots=True)
class LevelTarget:
    """Minimum construction of a figure at one level.

    Attributes:
        steps: Construction elements (steps, auxiliary points, objects) the figure needs.
        kinds: Distinct kinds of elements among them.
    """

    steps: int
    kinds: int


_M, _H, _VH = Difficulty.MEDIUM, Difficulty.HARD, Difficulty.VERY_HARD

_TARGETS: dict[str, dict[Difficulty, LevelTarget]] = {
    # Plane constructions: sentences of the construction, advanced element kinds.
    "plane_geometry": {
        _M: LevelTarget(3, 1),
        _H: LevelTarget(4, 2),
        _VH: LevelTarget(5, 3),
    },
    # Pyramids and prisms: auxiliary points, joined segments, sections.
    "solid_geometry": {
        _M: LevelTarget(1, 1),
        _H: LevelTarget(2, 2),
        _VH: LevelTarget(3, 3),
    },
    # Oxy: points, lines, circles, conics, polygons, vectors.
    "coordinate_plane": {
        _M: LevelTarget(3, 1),
        _H: LevelTarget(5, 2),
        _VH: LevelTarget(6, 3),
    },
    # Oxyz: points, planes, lines, spheres, polygons, vectors.
    "coordinate_space": {
        _M: LevelTarget(3, 1),
        _H: LevelTarget(4, 2),
        _VH: LevelTarget(5, 3),
    },
    # Round solids: solids in the object (a composite from "Vận dụng" on).
    "round_solid": {_H: LevelTarget(2, 1), _VH: LevelTarget(2, 2)},
}

# What the model may add to reach a level, per family (shown with the target).
ELEMENT_HINTS: dict[str, str] = {
    "plane_geometry": (
        "tiếp tuyến, cát tuyến, giao điểm thứ hai với đường tròn, đường cao/hình chiếu, đường "
        "kính, đường tròn phụ, song song, phân giác, giao điểm của hai đường"
    ),
    "solid_geometry": (
        "tâm đáy, trung điểm/điểm chia trên cạnh, hình chiếu vuông góc (foot) của một đỉnh lên "
        "một cạnh hoặc một mặt, giao điểm của hai đường, thiết diện, đoạn nối phụ"
    ),
    "coordinate_plane": (
        "thêm điểm (chân đường cao, trung điểm, điểm đối xứng), đường thẳng, đường tròn, đa giác "
        "cần viền, vectơ"
    ),
    "coordinate_space": "thêm điểm, mặt phẳng, đường thẳng, mặt cầu, tam giác cần viền, vectơ",
    "round_solid": "ghép, khoét hoặc đặt vừa khít nhiều khối (trụ, nón, cầu/nửa cầu, vành trụ)",
}


def level_target(
    family: str, difficulty: Difficulty, grade: int | None = None
) -> LevelTarget | None:
    """The construction a figure of ``family`` needs at ``difficulty`` for ``grade``.

    Args:
        family: Figure family name (``FIGURE_FAMILIES`` key).
        difficulty: Level of the slot.
        grade: School grade of the request, or None.

    Returns:
        The target, or None when the family or level has none.
    """
    target = _TARGETS.get(family, {}).get(difficulty)
    if target is None:
        return None
    relief = grade_profile(grade).relief
    if not relief:
        return target
    return LevelTarget(
        max(1, target.steps - relief),
        max(1 if target.kinds else 0, target.kinds - relief),
    )


def figure_level_rule(
    family: str, difficulty: Difficulty, grade: int | None = None
) -> str:
    """Prompt line: how much the figure must contain at this level ("" when nothing).

    Args:
        family: Figure family name.
        difficulty: Level of the slot.
        grade: School grade of the request.

    Returns:
        One Vietnamese line ending with a newline, or "".
    """
    target = level_target(family, difficulty, grade)
    if target is None:
        return ""
    unit = "câu dựng" if family == "plane_geometry" else "yếu tố"
    return (
        f"Hình ở mức {difficulty.level_label()} cần ít nhất {target.steps} {unit}, thuộc ít nhất "
        f"{target.kinds} loại khác nhau (chọn từ: {ELEMENT_HINTS.get(family, 'các yếu tố phụ')}). "
        "Mọi yếu tố thêm vào phải được câu hỏi dùng tới.\n"
    )


_KIND_RULES: dict[QuestionKind, dict[Difficulty, str]] = {
    QuestionKind.MCQ: {
        _H: (
            "Câu trắc nghiệm mức Vận dụng: lời giải cần ít nhất hai bước suy luận; các phương án "
            "nhiễu là kết quả của những sai lầm thường gặp ở từng bước (quên một bước, nhầm công "
            "thức, nhầm dấu)."
        ),
        _VH: (
            "Câu trắc nghiệm mức Vận dụng cao: lời giải nối ít nhất ba bước và phải kết hợp nhiều "
            "kiến thức, không giải được bằng một công thức có sẵn; phương án nhiễu là kết quả của "
            "những sai lầm ở bước giữa; đúng một phương án đúng."
        ),
    },
    QuestionKind.TRUE_FALSE: {
        _H: (
            "Câu đúng/sai mức Vận dụng: bốn mệnh đề khó dần, mệnh đề c) và d) cần ít nhất hai bước "
            "suy luận từ các mệnh đề trước hoặc từ hình."
        ),
        _VH: (
            "Câu đúng/sai mức Vận dụng cao: bốn mệnh đề khó dần như một bài toán chia nhỏ, mệnh "
            "đề d) là kết luận cuối cần nối ít nhất ba bước."
        ),
    },
    QuestionKind.ESSAY: {
        _H: "Câu tự luận mức Vận dụng: bài nhiều bước, lời giải trình bày ít nhất hai bước suy luận.",
        _VH: (
            "Câu tự luận mức Vận dụng cao: bài tổng hợp, có thể chia các ý a), b), c) khó dần, ý "
            "sau dùng kết quả ý trước."
        ),
    },
}


def question_level_rule(
    kind: QuestionKind, difficulty: Difficulty, grade: int | None = None
) -> str:
    """Prompt line: what a hard item of this kind looks like for this grade ("" below Vận dụng).

    Args:
        kind: Question kind of the slot.
        difficulty: Level of the slot.
        grade: School grade of the request.

    Returns:
        One or two Vietnamese sentences ending with a newline, or "".
    """
    rule = _KIND_RULES.get(kind, {}).get(difficulty)
    if not rule:
        return ""
    if difficulty == Difficulty.VERY_HARD:
        rule += f" Độ khó tương đương câu khó nhất của {grade_profile(grade).exam}."
    return rule + "\n"
