"""Contract of the figure framework: every family, example, grade and level stays consistent.

These tests read the data (families, examples, level targets, curriculum stages) rather than
fixed cases, so a family, an example or a grade added later is checked without new tests.
"""

from __future__ import annotations

import math
import re

import pytest
from app.schemas.assignment_generation import (
    Difficulty,
    QuestionBlueprint,
    QuestionKind,
    TeacherRequest,
    VisualRole,
)
from app.services.assignment_generation.blueprint import build_blueprint
from app.services.assignment_generation.curriculum import (
    grade_profile,
    knowledge_scope,
    scope_violations,
)
from app.services.assignment_generation.curriculum.scope import _STAGES
from app.services.assignment_generation.figure_checks import expected_figure_value
from app.services.assignment_generation.figure_first import (
    figure_ir_kind,
    generate_figure_source,
)
from app.services.assignment_generation.figures.catalog import (
    FIGURE_FAMILIES,
    hard_variant,
    pick_example,
)
from app.services.assignment_generation.figures.complexity import (
    figure_complexity,
    figure_quality_feedback,
)
from app.services.assignment_generation.figures.example_ir import EXAMPLE_IR
from app.services.assignment_generation.figures.levels import (
    _TARGETS,
    ELEMENT_HINTS,
    level_target,
    question_level_rule,
)
from app.services.assignment_generation.figures.measure import figure_points
from app.services.assignment_generation.visual_affinity import _slot_family, slot_place
from app.services.figure_ir.check import invented, problems
from app.services.figure_ir.codec import encode
from app.services.figure_ir.models import FigureIR
from app.services.figure_ir.render import render_ir

HARD_LEVELS = (Difficulty.HARD, Difficulty.VERY_HARD)


# --- Families and examples ---------------------------------------------------------------


def test_every_level_target_and_hint_names_a_family() -> None:
    assert set(_TARGETS) <= set(FIGURE_FAMILIES)
    assert set(ELEMENT_HINTS) <= set(FIGURE_FAMILIES)
    assert set(_TARGETS) <= set(ELEMENT_HINTS)


def test_targets_grow_with_the_level() -> None:
    order = (Difficulty.MEDIUM, Difficulty.HARD, Difficulty.VERY_HARD)
    for family in _TARGETS:
        targets = [level_target(family, level) for level in order]
        known = [target for target in targets if target is not None]
        for lower, higher in zip(known, known[1:], strict=False):
            assert higher.steps >= lower.steps and higher.kinds >= lower.kinds, family


def _hard_examples() -> list[tuple[str, str]]:
    return [
        (name, hard_variant(example))
        for name, family in FIGURE_FAMILIES.items()
        if name in _TARGETS
        for example in family.examples
    ]


@pytest.mark.parametrize(
    "family",
    [
        name
        for name in _TARGETS
        if figure_ir_kind(FIGURE_FAMILIES[name]) in ("solid", "oxy", "oxyz")
    ],
)
def test_every_described_hard_example_has_a_description(family: str) -> None:
    # A pyramid, prism or coordinate figure is drawn from its description only: the hard
    # example the model starts from must come with one.
    for example in FIGURE_FAMILIES[family].examples:
        assert hard_variant(example) in EXAMPLE_IR, (family, example)


@pytest.mark.parametrize(("family", "example"), _hard_examples())
def test_every_hard_example_reaches_the_hardest_level(
    family: str, example: str
) -> None:
    source = encode(EXAMPLE_IR[example]) if example in EXAMPLE_IR else example
    if figure_complexity(source) is None:
        pytest.skip("drawn from a template wording: no construction to count")
    for level in HARD_LEVELS:
        assert figure_quality_feedback(source, level, family) == "", (
            family,
            level,
            example,
        )


@pytest.mark.parametrize("example", list(EXAMPLE_IR))
def test_example_descriptions_draw_and_invent_no_number(example: str) -> None:
    ir = EXAMPLE_IR[example]
    assert problems(ir) == []
    assert invented(ir, example) == []
    assert render_ir(ir).points


def test_a_bare_pyramid_is_too_simple_for_van_dung() -> None:
    bare = encode(
        FigureIR.model_validate(
            {
                "kind": "solid",
                "solid": {
                    "kind": "pyramid",
                    "base": "square",
                    "base_vertices": ["A", "B", "C", "D"],
                    "apex": "S",
                    "apex_over": "vertex",
                    "apex_ref": "A",
                    "lengths": [{"edge": "AB", "value": 4}, {"edge": "SA", "value": 3}],
                },
            }
        )
    )
    feedback = figure_quality_feedback(bare, Difficulty.HARD, "solid_geometry", 11)
    assert "chưa đủ độ khó" in feedback and "hình chiếu" in feedback
    assert figure_quality_feedback(bare, Difficulty.EASY, "solid_geometry", 11) == ""


def test_hard_slots_start_from_the_exam_level_example_in_every_described_family() -> (
    None
):
    for family, topic in (
        ("solid_geometry", "Khoảng cách từ một điểm đến một mặt phẳng"),
        ("coordinate_plane", "Phương trình đường thẳng"),
        ("coordinate_space", "Tọa độ của vectơ trong không gian"),
    ):
        example = pick_example(FIGURE_FAMILIES[family], topic, 0, Difficulty.VERY_HARD)
        assert example in EXAMPLE_IR, (family, example)


# --- Grades ------------------------------------------------------------------------------


def test_lower_secondary_figures_need_less_construction() -> None:
    grade8 = level_target("plane_geometry", Difficulty.VERY_HARD, 8)
    grade9 = level_target("plane_geometry", Difficulty.VERY_HARD, 9)
    assert grade8 is not None and grade9 is not None
    assert grade8.steps < grade9.steps and grade8.kinds < grade9.kinds
    assert level_target("plane_geometry", Difficulty.HARD, 12) == level_target(
        "plane_geometry", Difficulty.HARD, 9
    )


@pytest.mark.parametrize("grade", range(6, 13))
def test_every_secondary_grade_has_its_exam(grade: int) -> None:
    assert grade_profile(grade).exam != grade_profile(None).exam
    assert "tốt nghiệp THPT" in question_level_rule(
        QuestionKind.MCQ, Difficulty.VERY_HARD, 12
    )


def test_hard_items_of_every_kind_get_a_level_rule() -> None:
    for kind in QuestionKind:
        for level in HARD_LEVELS:
            assert question_level_rule(kind, level, 10), (kind, level)
        assert question_level_rule(kind, Difficulty.EASY, 10) == ""


@pytest.mark.parametrize("grade", sorted(_STAGES))
def test_stage_rules_compile(grade: int) -> None:
    for pattern, scope in _STAGES[grade]:
        re.compile(pattern)
        for _, forbidden in scope.forbidden:
            re.compile(forbidden)


@pytest.mark.parametrize(
    ("grade", "chapter", "stage"),
    [
        (9, "Đường tròn", "grade9_circle"),
        (10, "Chương III. Hệ thức lượng trong tam giác", "grade10_triangle"),
        (10, "Chương IV. Vectơ", "grade10_vectors"),
        (10, "Chương VII. Phương pháp tọa độ trong mặt phẳng", "grade10_coordinates"),
        (11, "Quan hệ song song trong không gian", "grade11_parallel"),
        (11, "Quan hệ vuông góc trong không gian", "grade11_perpendicular"),
        (12, "Vectơ và hệ trục tọa độ trong không gian", "grade12_space_vectors"),
        (12, "Phương pháp tọa độ trong không gian", "grade12_space_equations"),
    ],
)
def test_each_chapter_finds_its_stage(grade: int, chapter: str, stage: str) -> None:
    scope = knowledge_scope(grade, chapter)
    assert scope is not None and scope.name == stage


def test_later_chapters_are_refused_in_described_figures() -> None:
    plane = "Trong không gian Oxyz: A(1; 0; 2); mặt phẳng (P): x + y + z - 6 = 0."
    assert scope_violations(plane, 12, "Vectơ và hệ trục tọa độ trong không gian")
    assert not scope_violations(plane, 12, "Phương pháp tọa độ trong không gian")
    line = "Hệ trục Oxy: A(1; 2); đường thẳng d: x + 2y - 3 = 0."
    assert scope_violations(line, 10, "Vectơ")
    pyramid = "Hình chóp S.ABCD. H là hình chiếu của A lên SB."
    assert scope_violations(pyramid, 11, "Quan hệ song song trong không gian")
    assert not scope_violations(pyramid, 11, "Quan hệ vuông góc trong không gian")


# --- Measured answers --------------------------------------------------------------------


def test_lengths_and_angles_are_measured_in_space() -> None:
    pyramid = next(ir for ir in EXAMPLE_IR.values() if ir.kind == "solid")
    source = encode(pyramid)
    found = expected_figure_value("Tính độ dài đoạn AH.", source)
    assert found is not None and math.isclose(found[1], 12 / 5)
    angle = expected_figure_value("Tính số đo góc SBA.", source)
    assert angle is not None and math.isclose(angle[1], math.degrees(math.atan(3 / 4)))


def test_a_solid_drawn_with_assumed_sizes_is_never_measured() -> None:
    parallelogram = FigureIR.model_validate(
        {
            "kind": "solid",
            "solid": {
                "kind": "pyramid",
                "base": "parallelogram",
                "base_vertices": ["A", "B", "C", "D"],
                "apex": "S",
                "apex_over": "vertex",
                "apex_ref": "A",
                "lengths": [{"edge": "AB", "value": 4}, {"edge": "SA", "value": 3}],
            },
        }
    )
    no_height = FigureIR.model_validate(
        {
            "kind": "solid",
            "solid": {
                "kind": "pyramid",
                "base": "square",
                "base_vertices": ["A", "B", "C", "D"],
                "apex": "S",
                "lengths": [{"edge": "AB", "value": 4}],
            },
        }
    )
    assert figure_points(encode(parallelogram)) is None
    assert figure_points(encode(no_height)) is None


def test_coordinates_are_measured_in_the_plane_and_in_space() -> None:
    oxy = next(ir for ir in EXAMPLE_IR.values() if ir.kind == "oxy")
    found = expected_figure_value("Tính độ dài cạnh BC.", encode(oxy))
    assert found is not None and math.isclose(found[1], math.hypot(8, 2))


def test_a_grade10_triangle_is_measured_by_the_cosine_rule() -> None:
    source = "Cho tam giác ABC có AB = 6 cm, AC = 8 cm, góc A = 60°."
    found = expected_figure_value("Tính độ dài cạnh BC.", source)
    assert found is not None and math.isclose(found[1], math.sqrt(52))


# --- Per-slot chapter and lesson ---------------------------------------------------------


def _plan_request(plan: list[dict[str, object]], chapter: str | None) -> TeacherRequest:
    return TeacherRequest.model_validate(
        {
            "subject": "Toán",
            "grade": 10,
            "chapter": chapter,
            "topics": [str(item["topic"]) for item in plan],
            "question_count": len(plan),
            "question_distribution": {"mcq": len(plan), "true_false": 0, "essay": 0},
            "difficulty_distribution": {"easy": 0, "medium": 0, "hard": 1},
            "total_score": 10,
            "question_plan": plan,
        }
    )


def test_each_slot_keeps_its_own_chapter_and_lesson() -> None:
    request = _plan_request(
        [
            {
                "topic": "Tính được độ dài một cạnh khi biết hai cạnh và góc xen giữa",
                "question_type": "mcq",
                "difficulty": "hard",
                "chapter": "Chương III. Hệ thức lượng trong tam giác",
                "lesson": "Bài 6. Hệ thức lượng trong tam giác",
            },
            {
                "topic": "Tính tổng của hai vectơ",
                "question_type": "mcq",
                "difficulty": "hard",
                "chapter": "Chương IV. Vectơ",
                "lesson": "Bài 8. Tổng và hiệu của hai vectơ",
            },
        ],
        chapter="Chương III. Hệ thức lượng trong tam giác; Chương IV. Vectơ",
    )
    slots = build_blueprint(request)
    assert [slot.chapter for slot in slots] == [
        "Chương III. Hệ thức lượng trong tam giác",
        "Chương IV. Vectơ",
    ]
    # The requirement sentence names no figure; the lesson does.
    assert slots[0].visual_family == "plane_geometry"
    assert slots[0].visual_role != VisualRole.NONE
    assert slot_place(slots[1], request.chapter) == (
        "Chương IV. Vectơ",
        "Bài 8. Tổng và hiệu của hai vectơ",
    )
    assert knowledge_scope(10, *slot_place(slots[0], request.chapter)).name == "grade10_triangle"  # type: ignore[union-attr]


def test_a_slot_without_a_place_keeps_the_request_chapter() -> None:
    slot = QuestionBlueprint(
        sequence=1,
        question_type=QuestionKind.MCQ,
        topic="Ôn tập chương",
        difficulty=Difficulty.HARD,
        score=1,
    )
    assert slot_place(slot, "Đường tròn") == ("Đường tròn", "Ôn tập chương")
    assert _slot_family(slot, "Đường tròn")[1] == "plane_geometry"


# --- Prompts -----------------------------------------------------------------------------


class _CapturingLLM:
    """Records the messages and answers with an empty figure."""

    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []

    async def create_structured_completion(self, *, messages, response_model, temperature):  # type: ignore[no-untyped-def]
        self.messages = messages
        return response_model(figure_source="Cho hình chóp S.ABC.")


@pytest.mark.asyncio
async def test_a_hard_described_figure_is_asked_with_its_target_and_example_description() -> (
    None
):
    from app.services.assignment_generation.context_builder import GenerationContext

    llm = _CapturingLLM()
    family = FIGURE_FAMILIES["solid_geometry"]
    slot = QuestionBlueprint(
        sequence=1,
        question_type=QuestionKind.MCQ,
        topic="Khoảng cách từ một điểm đến một mặt phẳng",
        difficulty=Difficulty.VERY_HARD,
        score=1,
    )
    example = pick_example(family, slot.topic, 0, slot.difficulty)
    await generate_figure_source(
        llm,
        slot,
        GenerationContext(prompt_text="", chunk_ids=[]),
        family,
        example=example,
        grade=11,
    )
    system, user = llm.messages[0]["content"], llm.messages[1]["content"]
    target = level_target("solid_geometry", Difficulty.VERY_HARD, 11)
    assert target is not None
    assert "only change" not in system.lower() and "auxiliary points" in system
    assert f"ít nhất {target.steps} yếu tố" in user
    assert "figure_ir của hình mẫu" in user and '"foot"' in user
    assert "Câu trắc nghiệm mức Vận dụng cao" in user
