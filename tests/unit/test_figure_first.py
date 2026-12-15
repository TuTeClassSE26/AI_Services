"""Figure-carrying questions: slot choice, figure-first generation, and extraction."""

import pytest
from app.core.config import Settings
from app.schemas.assignment_generation import (
    EssayBatchDraft,
    EssayDraft,
    FigureSourceDraft,
    GeneratedMcq,
    McqBatchDraftWithSolution,
    McqChoice,
    McqDraftWithSolution,
    PlannedQuestion,
    QuestionDistribution,
    QuestionKind,
    SequencedEssayDraft,
    SequencedMcqDraftWithSolution,
    TeacherRequest,
    VerificationStatus,
    VisualRole,
)
from app.schemas.chunk import SolutionMethod
from app.schemas.stem_visual import FinalQuestionSnapshot, VisualPolicy
from app.services.assignment_generation.blueprint import build_blueprint
from app.services.assignment_generation.context_builder import GenerationContext
from app.services.assignment_generation.figure_first import (
    FIGURE_DATA_MARKER,
    FigureEssayDraft,
    FigureMcqDraftWithSolution,
    FigureTrueFalseDraftWithSolution,
    figure_domain,
    figure_ir_kind,
    generate_figure_question_draft,
    salvage_figure_question,
    stem_is_figure_dependent,
    strip_figure_data,
)
from app.services.assignment_generation.figures.catalog import (
    DESCRIBED_ONLY_EXAMPLES,
    FIGURE_FAMILIES,
    pick_example,
)
from app.services.assignment_generation.llm_review_fix import (
    EssaySolveResult,
    McqReviewFixResult,
)
from app.services.assignment_generation.pipeline import AssignmentGenerationPipeline
from app.services.assignment_generation.verifiers import verify_mcq
from app.services.assignment_generation.visual_affinity import (
    MAX_FIGURES_FOCUSED_ASSIGNMENT,
    MAX_FIGURES_PER_ASSIGNMENT,
    VisualAffinity,
    classify_topic,
)
from app.services.essay_grading.retrieval_service import RetrievalResultItem
from app.services.essay_grading.rubric_generator import GeneratedRubricResult
from app.services.stem_visual.need_assessor import DefaultNeedAssessor
from app.services.stem_visual.problem_extractor import RuleBasedProblemExtractor
from pydantic import BaseModel

GRAPH_TOPIC = "Hiểu được đồ thị và bảng biến thiên của hàm số bậc ba"
RULE_TOPIC = "Nắm được quy tắc tính đạo hàm"
TRIANGLE_TOPIC = "Giải tam giác và ứng dụng"
PARABOLA = "Cho parabol (P): y = x^2 - 4x + 3."


def _request(
    topics: list[str],
    count: int,
    subject: str = "Toán",
    grade: int = 12,
    *,
    essay: int = 0,
    difficulty: tuple[float, float, float] = (1, 0, 0),
    chapter: str | None = "Ứng dụng đạo hàm",
) -> TeacherRequest:
    easy, medium, hard = difficulty
    return TeacherRequest.model_validate(
        {
            "subject": subject,
            "grade": grade,
            "chapter": chapter,
            "topics": topics,
            "question_count": count,
            "question_distribution": {
                "mcq": count - essay,
                "true_false": 0,
                "essay": essay,
            },
            "difficulty_distribution": {"easy": easy, "medium": medium, "hard": hard},
            "total_score": float(count),
        }
    )


def _figure_count(request: TeacherRequest) -> int:
    return sum(
        1 for slot in build_blueprint(request) if slot.visual_role != VisualRole.NONE
    )


def test_topic_affinity_follows_the_learning_outcome() -> None:
    assert classify_topic(GRAPH_TOPIC)[0] == VisualAffinity.REQUIRED
    assert classify_topic(RULE_TOPIC) == (VisualAffinity.NONE, None)
    assert classify_topic(TRIANGLE_TOPIC) == (
        VisualAffinity.OPTIONAL,
        "plane_geometry",
    )
    assert classify_topic("Dựa vào hình, giải tam giác")[0] == VisualAffinity.REQUIRED
    assert classify_topic("Hai tam giác đồng dạng") == (
        VisualAffinity.REQUIRED,
        "plane_geometry",
    )
    assert classify_topic("Đường tròn lượng giác") == (VisualAffinity.NONE, None)
    assert classify_topic("Nhận biết tọa độ của điểm") == (
        VisualAffinity.OPTIONAL,
        "coordinate_plane",
    )
    assert classify_topic("Nhận biết toạ độ của vectơ") == (
        VisualAffinity.OPTIONAL,
        "coordinate_plane",
    )
    # Oxyz figures are drawn from a structured description (coordinate_space).
    assert classify_topic("Phương pháp tọa độ trong không gian Oxyz") == (
        VisualAffinity.OPTIONAL,
        "coordinate_space",
    )


PLANE_TOPICS = ["Tiếp tuyến của đường tròn", "Tứ giác nội tiếp"]


def _figure_slots(request: TeacherRequest) -> list[tuple[str, str]]:
    return [
        (slot.difficulty.value, slot.question_type.value)
        for slot in build_blueprint(request)
        if slot.visual_role != VisualRole.NONE
    ]


def test_easy_graph_reading_gets_a_figure_on_every_other_slot() -> None:
    assert _figure_count(_request([GRAPH_TOPIC], 10)) == 5
    assert _figure_count(_request([GRAPH_TOPIC], 3)) == 2


def test_geometry_chapter_test_puts_figures_on_most_items_hardest_first() -> None:
    request = _request(
        PLANE_TOPICS, 10, grade=9, essay=4, difficulty=(0.4, 0.3, 0.3), chapter=None
    )
    slots = _figure_slots(request)
    assert ("hard", "essay") in slots
    assert sum(1 for level, _ in slots if level == "hard") == 3
    assert sum(1 for level, _ in slots if level == "medium") == 3
    # One geometry chapter: half of the recognition items are "cho hình vẽ..." items too.
    assert sum(1 for level, _ in slots if level == "easy") == 2


def test_easy_only_geometry_test_draws_every_other_item() -> None:
    request = _request(["Góc nội tiếp"], 6, grade=9, chapter=None)
    assert _figure_count(request) == 3


def test_multi_chapter_exam_draws_only_the_geometry_chapter() -> None:
    request = _request(
        ["Phương trình bậc hai", "Hệ thức Vi-ét", "Góc nội tiếp"],
        9,
        grade=9,
        essay=3,
        difficulty=(1 / 3, 1 / 3, 1 / 3),
        chapter=None,
    )
    slots = build_blueprint(request)
    drawn = {slot.topic for slot in slots if slot.visual_role != VisualRole.NONE}
    assert drawn == {"Góc nội tiếp"}


def test_figures_are_capped_hardest_first() -> None:
    request = _request(
        PLANE_TOPICS[:1], 20, grade=9, essay=6, difficulty=(0.4, 0.3, 0.3), chapter=None
    )
    slots = _figure_slots(request)
    # A one-chapter geometry test may carry more figures than a mixed test, still bounded.
    assert MAX_FIGURES_PER_ASSIGNMENT < len(slots) <= MAX_FIGURES_FOCUSED_ASSIGNMENT
    assert sum(1 for level, _ in slots if level == "hard") == 6
    assert sum(1 for level, _ in slots if level == "medium") == 6


def test_multi_chapter_test_gives_the_geometry_chapter_the_hard_slots() -> None:
    request = _request(
        ["Căn bậc hai", "Hệ phương trình bậc nhất hai ẩn", "Tiếp tuyến của đường tròn"],
        9,
        grade=9,
        essay=3,
        difficulty=(1 / 3, 1 / 3, 1 / 3),
        chapter=None,
    )
    slots = build_blueprint(request)
    geometry = [slot for slot in slots if slot.topic == "Tiếp tuyến của đường tròn"]
    assert len(geometry) == 3  # each chapter keeps its share of the test
    assert {slot.difficulty.value for slot in geometry} == {"easy", "medium", "hard"}
    assert any(
        slot.difficulty.value == "hard"
        and slot.question_type.value == "essay"
        and slot.visual_role != VisualRole.NONE
        for slot in geometry
    )


def test_example_for_a_hard_slot_is_already_hard_enough() -> None:
    from app.schemas.assignment_generation import Difficulty
    from app.services.assignment_generation.figures.catalog import (
        FIGURE_FAMILIES,
        pick_example,
    )
    from app.services.assignment_generation.figures.complexity import (
        figure_quality_feedback,
    )

    family = FIGURE_FAMILIES["plane_geometry"]
    for topic in (
        "Hệ thức lượng trong tam giác vuông",
        "Hai tam giác đồng dạng",
        "Hình chữ nhật",
        "Tiếp tuyến của đường tròn",
        "Góc nội tiếp",
        "Nửa đường tròn",
    ):
        for level in (Difficulty.HARD, Difficulty.VERY_HARD):
            example = pick_example(family, topic, 0, level)
            assert figure_quality_feedback(example, level) == "", (topic, level)


def test_optional_topics_draw_half_of_medium_and_hard_items_only() -> None:
    assert _figure_count(_request([TRIANGLE_TOPIC], 10)) == 0
    assert _figure_count(_request([TRIANGLE_TOPIC], 10, difficulty=(0, 0, 1))) == 5


def test_generic_topic_falls_back_to_the_chapter() -> None:
    generic = _request(
        ["Ôn tập chương"], 4, grade=9, difficulty=(0, 0, 1), chapter="Đường tròn"
    )
    algebra = _request(
        ["Phương trình bậc hai"], 4, grade=9, difficulty=(0, 0, 1), chapter="Đường tròn"
    )
    assert _figure_count(generic) == 4
    assert _figure_count(algebra) == 0


def test_teacher_plan_choice_overrides_the_table() -> None:
    plan = [
        {
            "topic": "Góc nội tiếp",
            "question_type": "mcq",
            "difficulty": "easy",
            "requires_visual": True,
        },
        {
            "topic": "Góc nội tiếp",
            "question_type": "mcq",
            "difficulty": "hard",
            "requires_visual": False,
        },
        {"topic": "Góc nội tiếp", "question_type": "mcq", "difficulty": "hard"},
    ]
    request = _request(["Góc nội tiếp"], 3, grade=9, chapter=None).model_copy(
        update={
            "question_plan": [PlannedQuestion.model_validate(item) for item in plan]
        }
    )
    roles = [slot.visual_role for slot in build_blueprint(request)]
    assert roles == [VisualRole.DATA, VisualRole.NONE, VisualRole.DATA]


def test_hard_geometry_essays_are_composite_problems_with_a_scaffold_figure() -> None:
    request = _request(
        PLANE_TOPICS, 10, grade=9, essay=4, difficulty=(0.4, 0.3, 0.3), chapter=None
    )
    roles = {
        (slot.difficulty.value, slot.question_type.value): slot.visual_role
        for slot in build_blueprint(request)
        if slot.visual_role != VisualRole.NONE
    }
    assert roles[("hard", "essay")] == VisualRole.SCAFFOLD
    assert roles[("medium", "mcq")] == VisualRole.DATA


def test_topics_without_a_figure_get_none() -> None:
    assert _figure_count(_request([RULE_TOPIC], 10)) == 0


def test_examples_rotate_within_the_topic() -> None:
    family = FIGURE_FAMILIES["plane_geometry"]
    first = pick_example(family, "Tiếp tuyến của đường tròn", 0)
    second = pick_example(family, "Tiếp tuyến của đường tròn", 1)
    assert first != second
    assert pick_example(family, "Tiếp tuyến của đường tròn", 2) == first


def test_other_subjects_get_no_figure() -> None:
    assert _figure_count(_request([GRAPH_TOPIC], 10, subject="Vật lý")) == 0


def test_primary_grades_get_no_figure() -> None:
    assert _figure_count(_request([TRIANGLE_TOPIC], 10, grade=5)) == 0


def test_trig_topic_picks_a_sine_example() -> None:
    family = FIGURE_FAMILIES["function_graph"]
    example = pick_example(family, "Xác định được đồ thị các hàm số y = sin x")
    assert "sin" in example


def test_figure_slots_need_a_visual() -> None:
    slots = build_blueprint(_request([GRAPH_TOPIC], 10))
    figure_slots = [slot for slot in slots if slot.visual_role == VisualRole.DATA]
    assert all(slot.requires_visual for slot in figure_slots)
    assert all(slot.visual_family in FIGURE_FAMILIES for slot in figure_slots)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "example"),
    [
        (name, example)
        for name, family in FIGURE_FAMILIES.items()
        for example in family.examples
    ],
)
async def test_family_examples_parse_to_their_template(name: str, example: str) -> None:
    family = FIGURE_FAMILIES[name]
    if example in DESCRIBED_ONLY_EXAMPLES:
        # Drawn from the figure_ir the model writes with it, never from the wording.
        assert figure_ir_kind(family) is not None
        return
    assert await figure_domain(example, QuestionKind.MCQ) in family.domains


def test_stem_must_point_at_the_figure_without_its_data() -> None:
    assert stem_is_figure_dependent(
        "Cho parabol (P) như hình bên. Tìm đỉnh của (P).", PARABOLA
    )
    assert not stem_is_figure_dependent(
        "Cho parabol y = x^2 - 4x + 3 như hình bên. Tìm đỉnh.", PARABOLA
    )
    assert not stem_is_figure_dependent("Cho parabol (P). Tìm đỉnh của (P).", PARABOLA)


def _choices() -> list[McqChoice]:
    return [
        McqChoice(label=label, content=content)
        for label, content in zip(
            "ABCD", ["(2; -1)", "(-2; 1)", "(1; 0)", "(3; 0)"], strict=True
        )
    ]


def _plain_model(model: type[BaseModel]) -> type[BaseModel]:
    """The draft model without the family's optional figure_ir field (added per family)."""
    base = model.__base__
    if (
        "figure_ir" in model.model_fields
        and isinstance(base, type)
        and issubclass(base, BaseModel)
        and "figure_ir" not in base.model_fields
    ):
        return base
    return model


class _FigureLLM:
    def __init__(
        self,
        figure_source: str,
        figure_stem: str,
        solution: str = "Từ đồ thị, đỉnh của parabol là (2; -1).",
        choices: list[McqChoice] | None = None,
        review: McqReviewFixResult | None = None,
    ) -> None:
        self._figure_source = figure_source
        self._figure_stem = figure_stem
        self._solution = solution
        self._choices = choices or _choices()
        self._review = review
        self.user_prompts: list[str] = []
        self.response_models: list[type[BaseModel]] = []

    async def create_structured_completion(
        self,
        messages: list[dict[str, object]],
        response_model: type[BaseModel],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> BaseModel:
        del model, temperature
        response_model = _plain_model(response_model)
        self.response_models.append(response_model)
        self.user_prompts.append(str(messages[-1]["content"]))
        if _plain_model(response_model) is FigureMcqDraftWithSolution:
            return FigureMcqDraftWithSolution(
                figure_source=self._figure_source,
                stem=self._figure_stem,
                choices=self._choices,
                solution=self._solution,
                model_answer="A",
            )
        if _plain_model(response_model) is FigureTrueFalseDraftWithSolution:
            return FigureTrueFalseDraftWithSolution.model_validate(
                {
                    "figure_source": self._figure_source,
                    "stem": self._figure_stem,
                    "solution": "Quan sát đồ thị để đánh giá các mệnh đề.",
                    "statements": [
                        {
                            "id": str(i),
                            "content": content,
                            "model_is_correct": i % 2 == 0,
                        }
                        for i, content in enumerate(
                            [
                                "Đồ thị cắt trục hoành.",
                                "Đồ thị không có đỉnh.",
                                "Đồ thị mở lên.",
                                "Đồ thị là đường thẳng.",
                            ],
                            1,
                        )
                    ],
                }
            )
        if _plain_model(response_model) is FigureEssayDraft:
            return FigureEssayDraft(
                figure_source=self._figure_source, stem=self._figure_stem
            )
        if _plain_model(response_model) is FigureSourceDraft:
            return FigureSourceDraft(figure_source=self._figure_source)
        if response_model is EssaySolveResult:
            return EssaySolveResult(final_answer="Đỉnh của đồ thị là (2; -1).")
        if response_model is EssayDraft:
            return EssayDraft(stem=self._figure_stem)
        if response_model is McqDraftWithSolution:
            return McqDraftWithSolution(
                stem=self._figure_stem,
                choices=self._choices,
                solution=self._solution,
                model_answer="A",
            )
        if response_model is McqReviewFixResult:
            if self._review is None:
                raise AssertionError("review result was not provided")
            return self._review
        if response_model is McqBatchDraftWithSolution:
            return McqBatchDraftWithSolution(
                items=[
                    SequencedMcqDraftWithSolution(
                        sequence=1,
                        stem="Tìm tọa độ đỉnh của parabol y = x^2 - 4x + 3.",
                        choices=_choices(),
                        solution="Đỉnh của parabol là (2; -1).",
                        model_answer="A",
                    )
                ]
            )
        if response_model is EssayBatchDraft:
            return EssayBatchDraft(
                items=[SequencedEssayDraft(sequence=1, stem=TEXT_ESSAY_STEM)]
            )
        raise AssertionError(f"unexpected response model {response_model.__name__}")


# The plain text item written when a figure item is dropped.
TEXT_ESSAY_STEM = (
    "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính độ dài BC."
)


class _EmptyRetrieval:
    async def retrieve_reference_rubrics(
        self, **kwargs: object
    ) -> list[RetrievalResultItem]:
        del kwargs
        return []


class _UnusedRubric:
    async def generate_rubric_for_question(self, **kwargs: object) -> object:
        del kwargs
        raise AssertionError("essay rubric should not run for an MCQ slot")


async def _run(
    llm: _FigureLLM,
    *,
    checker: bool = False,
    llm_verifier: bool = False,
    kind: QuestionKind = QuestionKind.MCQ,
    request: TeacherRequest | None = None,
    final_answer: str = "Đỉnh của đồ thị là (2; -1).",
    checkpoints: bool = False,
    include_rubric: bool = True,
):
    class _Rubric:
        async def generate_rubric_for_question(self, **kwargs):
            method = SolutionMethod(method_name="Đọc đồ thị")
            if checkpoints:
                method = SolutionMethod.model_validate(
                    {
                        "methodName": "Cách giải chính",
                        "checkpoints": [
                            {
                                "stepOrder": 1,
                                "name": "Kết luận",
                                "expectedOutcome": final_answer,
                            }
                        ],
                    }
                )
            return GeneratedRubricResult(
                question_id=kwargs["question_id"],
                raw_problem=kwargs["raw_problem"],
                solution_method=method,
                final_answer=final_answer,
            )

    pipeline = AssignmentGenerationPipeline(
        settings=Settings(
            _env_file=None,
            assignment_generation_max_retries_per_question=0,
            assignment_generation_concurrency=1,
            assignment_generation_include_solution=True,
            assignment_generation_include_rubric=include_rubric,
            assignment_generation_enable_checker=checker,
            assignment_generation_enable_llm_verifier=llm_verifier,
        ),
        retrieval=_EmptyRetrieval(),
        llm=llm,  # type: ignore[arg-type]
        rubric_generator=_Rubric() if kind == QuestionKind.ESSAY else _UnusedRubric(),  # type: ignore[arg-type]
    )
    if request is not None:
        return await pipeline.run(request)
    request = _request(["Đồ thị hàm số bậc hai"], 1)
    if kind != QuestionKind.MCQ:
        request = request.model_copy(
            update={
                "question_distribution": QuestionDistribution(
                    mcq=0,
                    true_false=int(kind == QuestionKind.TRUE_FALSE),
                    essay=int(kind == QuestionKind.ESSAY),
                )
            }
        )
    return await pipeline.run(request)


@pytest.mark.asyncio
async def test_valid_figure_keeps_the_data_role() -> None:
    llm = _FigureLLM(
        PARABOLA, "Cho parabol (P) có đồ thị như hình bên. Tìm tọa độ đỉnh của (P)."
    )
    result = await _run(llm)

    question = result.questions[0]
    assert question.visual_role == VisualRole.DATA
    assert question.figure_source == PARABOLA
    assert FIGURE_DATA_MARKER not in question.stem
    assert question.text_fallback_stem is not None
    assert question.text_fallback_stem.startswith(PARABOLA)
    assert "hình bên" not in question.text_fallback_stem
    assert llm.response_models == [FigureMcqDraftWithSolution]
    assert "Mẫu dữ kiện hình" in llm.user_prompts[0]


@pytest.mark.asyncio
async def test_essay_uses_one_figure_draft_call() -> None:
    llm = _FigureLLM(
        PARABOLA,
        "Quan sát đồ thị parabol (P) trong hình bên. Hãy xác định tọa độ đỉnh của (P).",
    )
    result = await _run(llm, kind=QuestionKind.ESSAY)

    assert result.questions[0].visual_role == VisualRole.DATA
    assert result.questions[0].figure_source == PARABOLA
    assert llm.response_models == [FigureEssayDraft]


@pytest.mark.asyncio
async def test_figure_essay_without_rubric_keeps_its_figure_and_answer() -> None:
    llm = _FigureLLM(
        PARABOLA,
        "Quan sát đồ thị parabol (P) trong hình bên. Hãy xác định tọa độ đỉnh của (P).",
    )
    result = await _run(llm, kind=QuestionKind.ESSAY, include_rubric=False)

    question = result.questions[0]
    assert question.figure_source == PARABOLA
    assert question.final_answer == "Đỉnh của đồ thị là (2; -1)."
    assert question.solution_method.checkpoints == []
    assert llm.response_models == [FigureEssayDraft, EssaySolveResult]
    assert FIGURE_DATA_MARKER.strip() in llm.user_prompts[-1]


@pytest.mark.asyncio
async def test_true_false_writer_returns_figure_and_draft_together() -> None:
    llm = _FigureLLM(
        PARABOLA,
        "Quan sát đồ thị parabol (P) trong hình bên. Xét tính đúng sai của các mệnh đề sau.",
    )
    request = _request(["Đồ thị hàm số bậc hai"], 1).model_copy(
        update={
            "question_distribution": QuestionDistribution(mcq=0, true_false=1, essay=0)
        }
    )
    slot = build_blueprint(request)[0]
    draft = await generate_figure_question_draft(
        llm,
        slot,
        GenerationContext(),
        FIGURE_FAMILIES[slot.visual_family],
        include_solution=True,
        example=PARABOLA,
    )

    assert isinstance(draft, FigureTrueFalseDraftWithSolution)
    assert draft.figure_source == PARABOLA
    assert llm.response_models == [FigureTrueFalseDraftWithSolution]


@pytest.mark.asyncio
async def test_leaking_stem_falls_back_to_a_text_question() -> None:
    llm = _FigureLLM(
        PARABOLA, "Cho parabol y = x^2 - 4x + 3 như hình bên. Tìm tọa độ đỉnh."
    )
    result = await _run(llm)

    question = result.questions[0]
    assert question.visual_role == VisualRole.NONE
    assert question.figure_source is None
    assert len(result.questions) == 1
    assert llm.response_models.count(FigureSourceDraft) == 0
    assert llm.response_models.count(FigureMcqDraftWithSolution) == 1
    assert llm.response_models.count(McqDraftWithSolution) == 2
    assert McqBatchDraftWithSolution not in llm.response_models
    assert "y = x^2 - 4x + 3" in question.stem


@pytest.mark.asyncio
async def test_leaking_solution_is_stripped_and_keeps_the_data_role() -> None:
    llm = _FigureLLM(
        PARABOLA,
        "Cho parabol (P) có đồ thị như hình bên. Tìm tọa độ đỉnh của (P).",
        solution="Với y = x^2 - 4x + 3, đỉnh có hoành độ 2 nên đỉnh là (2; -1).",
    )
    result = await _run(llm)

    question = result.questions[0]
    assert question.visual_role == VisualRole.DATA
    assert question.figure_source == PARABOLA
    assert "x^2" not in question.solution
    assert llm.response_models == [FigureMcqDraftWithSolution]
    assert McqBatchDraftWithSolution not in llm.response_models


@pytest.mark.asyncio
async def test_checked_vertex_question_keeps_the_data_role() -> None:
    llm = _FigureLLM(
        PARABOLA, "Cho parabol (P) có đồ thị như hình bên. Tìm tọa độ đỉnh của (P)."
    )
    result = await _run(llm, checker=True)

    question = result.questions[0]
    assert question.visual_role == VisualRole.DATA
    assert question.verification_status == VerificationStatus.PASSED
    assert question.correct_labels == ["A"]


@pytest.mark.asyncio
async def test_unverified_figure_question_falls_back_to_a_text_question() -> None:
    llm = _FigureLLM(
        "Cho hàm số y = x^3 - 3x + 1.",
        "Cho hàm số y = f(x) có đồ thị như hình bên. Hàm số có bao nhiêu điểm cực trị?",
        solution="Từ đồ thị, hàm số có hai điểm cực trị.",
        choices=[
            McqChoice(label=label, content=content)
            for label, content in zip("ABCD", ["0", "1", "2", "3"], strict=True)
        ],
    )
    result = await _run(llm, checker=True)

    # A draft that failed verification is not published as text: the slot is written again.
    assert result.questions[0].visual_role == VisualRole.NONE
    assert result.questions[0].figure_source is None
    assert McqBatchDraftWithSolution in llm.response_models


@pytest.mark.asyncio
async def test_unparseable_figure_falls_back_to_a_text_question() -> None:
    llm = _FigureLLM("Một hình vẽ đẹp.", "Quan sát hình vẽ bên. Tìm tọa độ đỉnh.")
    result = await _run(llm)

    question = result.questions[0]
    assert question.visual_role == VisualRole.NONE
    assert McqDraftWithSolution not in llm.response_models
    assert llm.response_models[0] is FigureMcqDraftWithSolution
    assert FigureSourceDraft in llm.response_models[1:]
    assert "khuôn" in llm.user_prompts[1]


@pytest.mark.asyncio
async def test_invalid_combined_figure_is_repaired_before_writing_question() -> None:
    class _RepairLLM(_FigureLLM):
        async def create_structured_completion(
            self, messages, response_model, model=None, temperature=0.0
        ):
            if _plain_model(response_model) is FigureMcqDraftWithSolution:
                self._figure_source = "Một hình vẽ đẹp."
            elif _plain_model(response_model) is FigureSourceDraft:
                self._figure_source = PARABOLA
            return await super().create_structured_completion(
                messages, response_model, model=model, temperature=temperature
            )

    llm = _RepairLLM(PARABOLA, "Quan sát đồ thị parabol (P), tìm tọa độ đỉnh.")
    result = await _run(llm)

    assert result.questions[0].visual_role == VisualRole.DATA
    assert result.questions[0].figure_source == PARABOLA
    assert llm.response_models == [
        FigureMcqDraftWithSolution,
        FigureSourceDraft,
        McqDraftWithSolution,
    ]


@pytest.mark.asyncio
async def test_figure_provider_failure_is_not_hidden_by_fallback() -> None:
    class _FailingLLM(_FigureLLM):
        async def create_structured_completion(
            self, messages, response_model, model=None, temperature=0.0
        ):
            raise RuntimeError("provider unavailable")

    llm = _FailingLLM(PARABOLA, "Quan sát đồ thị bên.")
    with pytest.raises(RuntimeError, match="provider unavailable"):
        await _run(llm)


@pytest.mark.asyncio
async def test_figure_only_failure_keeps_the_slot_as_flagged_text() -> None:
    class _FigureFailsLLM(_FigureLLM):
        async def create_structured_completion(
            self, messages, response_model, model=None, temperature=0.0
        ):
            if response_model in (FigureMcqDraftWithSolution, FigureSourceDraft):
                raise RuntimeError("figure prompt rejected")
            return await super().create_structured_completion(
                messages, response_model, model=model, temperature=temperature
            )

    llm = _FigureFailsLLM(PARABOLA, "Tìm tọa độ đỉnh của parabol y = x^2 - 4x + 3.")
    result = await _run(llm)

    question = result.questions[0]
    assert question.visual_role == VisualRole.NONE
    assert "figure_not_drawn" in question.reject_reasons


@pytest.mark.asyncio
async def test_demoted_figure_question_is_flagged_for_the_teacher() -> None:
    llm = _FigureLLM(
        PARABOLA, "Cho parabol y = x^2 - 4x + 3 như hình bên. Tìm tọa độ đỉnh."
    )
    result = await _run(llm)

    question = result.questions[0]
    assert question.visual_role == VisualRole.NONE
    assert "figure_not_drawn" in question.reject_reasons
    assert "như hình bên" not in question.stem


def _snapshot(stem: str, figure_source: str | None, role: str) -> FinalQuestionSnapshot:
    return FinalQuestionSnapshot(
        job_id="job",
        sequence=1,
        question_type=QuestionKind.MCQ,
        stem=stem,
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="hash",
        figure_source=figure_source,
        visual_role=role,
    )


@pytest.mark.asyncio
async def test_extractor_reads_the_hidden_figure_data() -> None:
    snapshot = _snapshot(
        "Cho hàm số y = f(x) có đồ thị như hình bên. Hàm số có bao nhiêu điểm cực trị?",
        "Cho hàm số y = x^3 - 3x + 1.",
        "data",
    )
    extracted = await RuleBasedProblemExtractor().extract_problem_data(snapshot)

    assert extracted.is_successful
    assert extracted.candidate_data is not None
    assert extracted.candidate_data.domain in FIGURE_FAMILIES["function_graph"].domains


def test_figure_data_makes_the_visual_required() -> None:
    snapshot = _snapshot(
        "Hàm số y = f(x) có bao nhiêu điểm cực trị?",
        "Cho hàm số y = x^3 - 3x + 1.",
        "data",
    )
    assessment = DefaultNeedAssessor().assess_need(snapshot, VisualPolicy.AUTO)

    assert assessment.is_required


def test_strip_figure_data_removes_copied_formula() -> None:
    leaked = "Với y = x^2 - 4x + 3 ta có đỉnh (2; -1)."
    cleaned = strip_figure_data(leaked, PARABOLA)
    assert "x^2" not in cleaned
    assert "đỉnh (2; -1)" in cleaned


def test_salvage_keeps_a_passed_item_after_stripping_the_solution() -> None:
    question = GeneratedMcq(
        sequence=1,
        stem="Cho parabol (P) có đồ thị như hình bên. Tìm tọa độ đỉnh của (P).",
        choices=_choices(),
        correct_labels=["A"],
        solution="Với y = x^2 - 4x + 3 ta có đỉnh (2; -1).",
        model_answer="A",
        difficulty="easy",
        score=1.0,
        verification_status=VerificationStatus.PASSED,
        visual_role=VisualRole.DATA,
        figure_source=PARABOLA,
    )
    salvaged = salvage_figure_question(question, PARABOLA)
    assert salvaged.visual_role == VisualRole.DATA
    assert "x^2" not in salvaged.solution


@pytest.mark.asyncio
async def test_reviewer_does_not_see_the_formula_inside_stem() -> None:
    review = McqReviewFixResult(
        is_correct=True,
        stem=(
            "Cho parabol (P) có đồ thị như hình bên. Tìm tọa độ đỉnh của (P)."
            f"{FIGURE_DATA_MARKER}{PARABOLA}"
        ),
        choices=_choices(),
        solution="Với y = x^2 - 4x + 3, đỉnh là (2; -1).",
        model_answer="A",
        valid_choice_labels=["A"],
    )
    llm = _FigureLLM(
        PARABOLA,
        "Cho parabol (P) có đồ thị như hình bên. Tìm tọa độ đỉnh của (P).",
        review=review,
    )
    result = await _run(llm, llm_verifier=True)

    question = result.questions[0]
    review_prompt = next(
        prompt
        for prompt, model in zip(llm.user_prompts, llm.response_models, strict=True)
        if model is McqReviewFixResult
    )
    student_stem = review_prompt.split("Stem:\n", 1)[1].split("Hidden figure data", 1)[
        0
    ]
    assert "Cho parabol (P) có đồ thị như hình bên" in student_stem
    assert "y = x^2 - 4x + 3" not in student_stem
    assert "Hidden figure data" in review_prompt
    assert question.visual_role == VisualRole.DATA
    assert "x^2" not in question.solution
    assert McqBatchDraftWithSolution not in llm.response_models


def test_parabola_checker_accepts_monotonicity_from_figure_data() -> None:
    slot = build_blueprint(_request(["Đồ thị hàm số bậc hai"], 1))[0]
    stem = (
        "Quan sát hình vẽ bên biểu diễn đồ thị của một hàm số bậc hai. "
        "Hãy chọn khẳng định đúng về tính đơn điệu của hàm số.\n"
        "Dữ kiện trong hình (học sinh chỉ thấy hình vẽ; lời giải phải đọc dữ kiện từ hình, "
        "không chép lại công thức hay số liệu này): Cho parabol (P): y = x^2 - 6x + 8."
    )
    draft = McqDraftWithSolution(
        stem=stem,
        choices=[
            McqChoice(
                label="A",
                content="Hàm số đồng biến trên (−∞; 3) và nghịch biến (3; +∞).",
            ),
            McqChoice(
                label="B",
                content="Hàm số nghịch biến trên (−∞; 3) và đồng biến trên (3; +∞).",
            ),
            McqChoice(
                label="C",
                content="Hàm số đồng biến trên (−∞; 2) và nghịch biến trên (2; +∞).",
            ),
            McqChoice(
                label="D",
                content="Hàm số nghịch biến trên (−∞; 4) và đồng biến trên (4; +∞).",
            ),
        ],
        solution="Từ đồ thị, parabol mở lên và có đỉnh tại x = 3.",
        model_answer="B",
    )
    question = verify_mcq(slot, draft, [])
    assert question.verification_status == VerificationStatus.PASSED
    assert question.correct_labels == ["B"]


TANGENT_FIGURE = (
    "Cho đường tròn (O; 5 cm). Lấy điểm A nằm ngoài (O) sao cho OA = 13 cm. "
    "Kẻ các tiếp tuyến AB, AC với (O) (B, C là các tiếp điểm). "
    "Gọi H là giao điểm của OA và BC."
)
SIMPLE_FIGURE = "Cho tam giác ABC vuông tại A có AB = 6 cm, AC = 8 cm. Kẻ đường cao AH của tam giác ABC."


def _geometry_request(
    kind: QuestionKind, difficulty: tuple[float, float, float]
) -> TeacherRequest:
    return _request(
        ["Tiếp tuyến của đường tròn"],
        1,
        grade=9,
        essay=int(kind == QuestionKind.ESSAY),
        difficulty=difficulty,
        chapter=None,
    )


def _length_choices(*values: str) -> list[McqChoice]:
    return [
        McqChoice(label=label, content=value)
        for label, value in zip("ABCD", values, strict=True)
    ]


@pytest.mark.asyncio
async def test_key_that_disagrees_with_the_figure_is_not_kept_as_a_figure_question() -> (
    None
):
    llm = _FigureLLM(
        TANGENT_FIGURE,
        "Cho hình vẽ bên (độ dài tính theo cm), AB là tiếp tuyến của (O). Tính độ dài AB.",
        solution="Từ hình, AB vuông góc với OB nên tính theo Pythagore.",
        choices=_length_choices("10 cm", "12 cm", "13 cm", "11 cm"),
    )
    result = await _run(llm, request=_geometry_request(QuestionKind.MCQ, (0, 1, 0)))

    # A key that disagrees with the figure fails verification: the slot is written
    # again as a text item instead of publishing the wrong draft.
    question = result.questions[0]
    assert "figure_answer_mismatch" not in question.reject_reasons
    assert question.visual_role == VisualRole.NONE
    assert McqBatchDraftWithSolution in llm.response_models


@pytest.mark.asyncio
async def test_key_that_matches_the_figure_keeps_the_figure() -> None:
    llm = _FigureLLM(
        TANGENT_FIGURE,
        "Cho hình vẽ bên (độ dài tính theo cm), AB là tiếp tuyến của (O). Tính độ dài AB.",
        solution="Từ hình, AB vuông góc với OB nên tính theo Pythagore.",
        choices=_length_choices("12 cm", "10 cm", "13 cm", "11 cm"),
    )
    result = await _run(llm, request=_geometry_request(QuestionKind.MCQ, (0, 1, 0)))

    question = result.questions[0]
    assert question.visual_role == VisualRole.DATA
    assert question.reject_reasons == []


@pytest.mark.asyncio
async def test_too_simple_figure_for_a_hard_item_is_retried_then_flagged() -> None:
    llm = _FigureLLM(
        SIMPLE_FIGURE,
        "Cho hình vẽ bên (độ dài tính theo cm). Tính độ dài AH.",
        solution="Từ hình, dùng hệ thức lượng trong tam giác vuông.",
        choices=_length_choices("4,8 cm", "5 cm", "6 cm", "3,6 cm"),
    )
    result = await _run(llm, request=_geometry_request(QuestionKind.MCQ, (0, 0, 1)))

    question = result.questions[0]
    assert question.visual_role == VisualRole.DATA
    assert "figure_below_difficulty" in question.reject_reasons
    assert llm.response_models.count(FigureSourceDraft) == 2
    assert "chưa đủ độ khó" in llm.user_prompts[1]


COMPOSITE_STEM = (
    "Cho đường tròn (O; 5 cm) và điểm A nằm ngoài (O) sao cho OA = 13 cm. Kẻ các tiếp tuyến "
    "AB, AC với (O) (B, C là các tiếp điểm). Gọi H là giao điểm của OA và BC.\n"
    "a) Chứng minh tứ giác ABOC nội tiếp.\n"
    "b) Chứng minh OA vuông góc với BC tại H và AB^2 = AH.AO.\n"
    "c) Tính độ dài AB."
)


@pytest.mark.asyncio
async def test_hard_geometry_essay_is_a_composite_problem_with_a_scaffold_figure() -> (
    None
):
    llm = _FigureLLM(TANGENT_FIGURE, COMPOSITE_STEM)
    result = await _run(
        llm,
        kind=QuestionKind.ESSAY,
        request=_geometry_request(QuestionKind.ESSAY, (0, 0, 1)),
        final_answer="AB = 12 cm",
        checkpoints=True,
    )

    question = result.questions[0]
    assert question.visual_role == VisualRole.SCAFFOLD
    assert question.figure_source == TANGENT_FIGURE
    assert question.stem.startswith("Cho đường tròn (O; 5 cm)")
    assert question.text_fallback_stem is None
    assert "bài hình học tổng hợp" in llm.user_prompts[0]


@pytest.mark.asyncio
async def test_composite_problem_with_a_wrong_final_answer_is_not_kept() -> None:
    llm = _FigureLLM(TANGENT_FIGURE, COMPOSITE_STEM)
    result = await _run(
        llm,
        kind=QuestionKind.ESSAY,
        request=_geometry_request(QuestionKind.ESSAY, (0, 0, 1)),
        final_answer="AB = 10 cm",
        checkpoints=True,
    )

    # The wrong composite draft is dropped and the slot is written again as text.
    question = result.questions[0]
    assert "figure_answer_mismatch" not in question.reject_reasons
    assert question.visual_role == VisualRole.NONE
    assert question.stem == TEXT_ESSAY_STEM
    assert EssayBatchDraft in llm.response_models


def test_round_solids_are_illustrated_and_stated_in_words() -> None:
    assert classify_topic("Hình trụ và hình nón") == (
        VisualAffinity.REQUIRED,
        "round_solid",
    )
    # A sphere equation is an Oxyz figure, never a round solid.
    assert classify_topic("Phương trình mặt cầu") == (
        VisualAffinity.OPTIONAL,
        "coordinate_space",
    )
    request = _request(
        ["Hình trụ, hình nón, hình cầu"],
        4,
        grade=9,
        difficulty=(0, 0.5, 0.5),
        chapter=None,
    )
    slots = [
        slot for slot in build_blueprint(request) if slot.visual_role != VisualRole.NONE
    ]
    assert slots and all(slot.visual_role == VisualRole.SCAFFOLD for slot in slots)
    assert {slot.visual_family for slot in slots} == {"round_solid"}


def test_an_illustrated_solid_is_accepted_without_parts_when_the_stem_states_its_data() -> (
    None
):
    from app.schemas.assignment_generation import (
        GeneratedMcq,
        McqChoice,
        VerificationStatus,
    )
    from app.services.assignment_generation.figure_first import accepts_figure_question

    source = "Cho hình trụ có bán kính đáy r = 3 cm và chiều cao h = 5 cm."

    def item(stem: str) -> GeneratedMcq:
        return GeneratedMcq(
            sequence=1,
            stem=stem,
            difficulty="medium",
            score=1,
            verification_status=VerificationStatus.PASSED,
            visual_role=VisualRole.SCAFFOLD,
            figure_source=source,
            choices=[McqChoice(label=label, content=label) for label in "ABCD"],
        )

    assert accepts_figure_question(
        item(
            "Một bồn nước hình trụ (hình minh họa bên) có bán kính đáy 3 cm, chiều cao 5 cm. Thể tích bồn là"
        ),
        source,
    )
    assert not accepts_figure_question(
        item("Một bồn nước hình trụ như hình bên. Thể tích bồn là"), source
    )
