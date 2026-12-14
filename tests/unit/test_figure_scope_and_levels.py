"""Figure items grow with their level, inside the chapter's knowledge."""

import json

import pytest
from app.schemas.assignment_generation import (
    Difficulty,
    QuestionBlueprint,
    QuestionKind,
)
from app.schemas.stem_visual import VisualPolicy, VisualStatus
from app.services.assignment_generation.curriculum import (
    scope_feedback,
    scope_rule,
    scope_violations,
)
from app.services.assignment_generation.figure_first import (
    family_level_rules,
    figure_domain,
)
from app.services.assignment_generation.figures.catalog import (
    FIGURE_FAMILIES,
    example_topic,
    pick_example,
)
from app.services.assignment_generation.visual_affinity import (
    _slot_family,
    classify_topic,
)
from app.services.stem_visual.pipeline import StemVisualPipeline

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)


def _slot(difficulty: Difficulty, family: str = "solid_geometry") -> QuestionBlueprint:
    return QuestionBlueprint(
        sequence=1,
        question_type=QuestionKind.ESSAY,
        topic="Khoảng cách",
        difficulty=difficulty,
        score=1,
        visual_family=family,
    )


def test_a_right_triangle_chapter_figure_may_not_use_circles() -> None:
    chapter = "Hệ thức lượng trong tam giác vuông"
    source = "Cho tam giác ABC vuông tại A. Vẽ đường tròn (I) đường kính AH."
    assert scope_violations(source, 9, chapter) == ["đường tròn"]
    assert "chương học sau" in scope_feedback(source, 9, chapter)
    # Circles chapter may reuse right triangles, but not inscribed quadrilaterals.
    assert scope_violations(source, 9, "Đường tròn") == []
    assert scope_violations(
        "Cho tứ giác ABCD nội tiếp đường tròn (O).", 9, "Đường tròn"
    )
    assert (
        scope_violations(
            "Cho tứ giác ABCD nội tiếp đường tròn (O).",
            9,
            "Đường tròn ngoại tiếp và đường tròn nội tiếp",
        )
        == []
    )
    assert "KHÔNG dùng kiến thức của chương học sau" in scope_rule(10, "Vectơ")


@pytest.mark.asyncio
async def test_a_hard_right_triangle_example_stays_in_its_chapter() -> None:
    def forbid(text: str) -> bool:
        return bool(scope_violations(text, 9, "Hệ thức lượng trong tam giác vuông"))

    example = pick_example(
        FIGURE_FAMILIES["plane_geometry"],
        "Hệ thức lượng trong tam giác vuông",
        0,
        Difficulty.HARD,
        forbid,
    )
    assert not forbid(example)
    assert await figure_domain(example, QuestionKind.ESSAY) == "math.plane_construction"


@pytest.mark.asyncio
@pytest.mark.parametrize("variant", range(5))
async def test_hard_round_solid_items_start_from_a_drawable_composite(
    variant: int,
) -> None:
    example = pick_example(
        FIGURE_FAMILIES["round_solid"], "Hình trụ, hình nón", variant, Difficulty.HARD
    )
    assert await figure_domain(example, QuestionKind.ESSAY) == "math.figure_ir"
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(example), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    figure = json.loads(result.problem_data.figure_ir)["round"]
    # A composite: two objects, or a stack of several solids, or a ring or band on the wall.
    body = figure["bodies"][0]
    assert len(figure["bodies"]) > 1 or len(body["segments"]) > 1 or body["collars"]
    # An easy item keeps the plain textbook solid.
    easy = pick_example(
        FIGURE_FAMILIES["round_solid"], "Hình trụ", variant, Difficulty.EASY
    )
    assert "khoét" not in easy and "nửa hình cầu" not in easy


def test_level_rules_follow_the_teachers_level() -> None:
    family = FIGURE_FAMILIES["solid_geometry"]
    assert "Vận dụng cao" in family_level_rules(family, _slot(Difficulty.VERY_HARD))
    assert "gần mức vận dụng cao" in family_level_rules(family, _slot(Difficulty.HARD))
    medium = family_level_rules(family, _slot(Difficulty.MEDIUM))
    assert medium and "vận dụng cao" not in medium.casefold()
    assert (
        family_level_rules(FIGURE_FAMILIES["plane_geometry"], _slot(Difficulty.HARD))
        == ""
    )


GRADE10_CHAPTER3 = "Chương 3: Hệ thức lượng trong tam giác"


@pytest.mark.parametrize(
    "topic",
    [
        "Hệ thức lượng trong tam giác",
        GRADE10_CHAPTER3,
        "Bài 6: Hệ thức lượng trong tam giác",
    ],
)
def test_grade10_triangle_relations_are_plane_constructions(topic: str) -> None:
    # "trong tam giác" (in a triangle) folds like "trọng tâm" but is not a centroid; the
    # sine and cosine rules are drawn as plane constructions, as grade 9 geometry is.
    assert classify_topic(topic)[1] == "plane_geometry"


def test_centroid_is_still_plane_geometry() -> None:
    assert classify_topic("Trọng tâm tam giác")[1] == "plane_geometry"
    assert classify_topic("Hệ thức lượng trong tam giác vuông")[1] == "plane_geometry"


@pytest.mark.parametrize(
    "topic", ["Ôn tập chương 3", "Kiểm tra giữa kì", "Bài tập cuối chương III"]
)
def test_generic_slot_of_grade10_chapter3_draws_no_grade9_circle(topic: str) -> None:
    slot = QuestionBlueprint(
        sequence=1,
        question_type=QuestionKind.ESSAY,
        topic=topic,
        difficulty=Difficulty.HARD,
        score=1,
    )
    _, family = _slot_family(slot, GRADE10_CHAPTER3)
    assert family in (None, "plane_geometry")
    if family is not None:
        example = pick_example(
            FIGURE_FAMILIES[family],
            example_topic(topic, GRADE10_CHAPTER3),
            0,
            Difficulty.HARD,
        )
        assert "đường tròn" not in example


def test_example_topic_uses_the_chapter_only_for_generic_topics() -> None:
    assert example_topic("Ôn tập chương 3", GRADE10_CHAPTER3) == GRADE10_CHAPTER3
    assert example_topic("Định lí côsin", GRADE10_CHAPTER3) == "Định lí côsin"
    assert example_topic("Ôn tập chương 3", None) == "Ôn tập chương 3"


@pytest.mark.parametrize("variant", range(3))
@pytest.mark.parametrize("difficulty", [Difficulty.MEDIUM, Difficulty.HARD])
def test_plane_topic_naming_no_configuration_starts_without_a_circle(
    variant: int, difficulty: Difficulty
) -> None:
    example = pick_example(
        FIGURE_FAMILIES["plane_geometry"], "Trọng tâm tam giác", variant, difficulty
    )
    assert "(O" not in example


def test_circle_chapter_review_still_gets_a_circle() -> None:
    topic = example_topic("Ôn tập chương", "Chương 5: Đường tròn")
    example = pick_example(FIGURE_FAMILIES["plane_geometry"], topic, 0, Difficulty.HARD)
    assert "đường tròn" in example
