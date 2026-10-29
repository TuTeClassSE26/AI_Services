"""Figure-carrying questions: slot choice, figure-first generation, and extraction."""

import pytest
from app.core.config import Settings
from app.schemas.assignment_generation import (
    FigureSourceDraft,
    GeneratedMcq,
    McqBatchDraftWithSolution,
    McqChoice,
    McqDraftWithSolution,
    QuestionDistribution,
    QuestionKind,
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
    generate_figure_question_draft,
    salvage_figure_question,
    stem_is_figure_dependent,
    strip_figure_data,
)
from app.services.assignment_generation.llm_review_fix import McqReviewFixResult
from app.services.assignment_generation.pipeline import AssignmentGenerationPipeline
from app.services.assignment_generation.verifiers import verify_mcq
from app.services.assignment_generation.visual_affinity import (
    FIGURE_FAMILIES,
    VisualAffinity,
    classify_topic,
    pick_example,
    visual_quota,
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
    topics: list[str], count: int, subject: str = "Toán", grade: int = 12
) -> TeacherRequest:
    return TeacherRequest.model_validate(
        {
            "subject": subject,
            "grade": grade,
            "chapter": "Ứng dụng đạo hàm",
            "topics": topics,
            "question_count": count,
            "question_distribution": {"mcq": count, "true_false": 0, "essay": 0},
            "difficulty_distribution": {"easy": 1, "medium": 0, "hard": 0},
            "total_score": float(count),
        }
    )


def _figure_count(request: TeacherRequest) -> int:
    return sum(
        1 for slot in build_blueprint(request) if slot.visual_role == VisualRole.DATA
    )


def test_topic_affinity_follows_the_learning_outcome() -> None:
    assert classify_topic(GRAPH_TOPIC)[0] == VisualAffinity.REQUIRED
    assert classify_topic(RULE_TOPIC) == (VisualAffinity.NONE, None)
    assert classify_topic(TRIANGLE_TOPIC) == (
        VisualAffinity.OPTIONAL,
        "general_triangle",
    )
    assert classify_topic("Dựa vào hình, giải tam giác")[0] == VisualAffinity.REQUIRED
    assert classify_topic("Hai tam giác đồng dạng") == (VisualAffinity.NONE, None)
    assert classify_topic("Nhận biết tọa độ của điểm") == (
        VisualAffinity.OPTIONAL,
        "coordinate_plane",
    )
    assert classify_topic("Nhận biết toạ độ của vectơ") == (
        VisualAffinity.OPTIONAL,
        "coordinate_plane",
    )
    assert classify_topic("Phương pháp tọa độ trong không gian Oxyz") == (
        VisualAffinity.NONE,
        None,
    )


def test_quota_is_between_ten_and_thirty_percent() -> None:
    assert visual_quota(10) == (1, 3)
    assert visual_quota(3) == (1, 1)
    assert visual_quota(50) == (5, 15)


def test_required_topics_fill_the_maximum() -> None:
    assert _figure_count(_request([GRAPH_TOPIC], 10)) == 3


def test_optional_topics_fill_only_the_minimum() -> None:
    assert _figure_count(_request([TRIANGLE_TOPIC], 10)) == 1


def test_topics_without_a_figure_get_none() -> None:
    assert _figure_count(_request([RULE_TOPIC], 10)) == 0


def test_short_exam_gets_one_figure() -> None:
    assert _figure_count(_request([GRAPH_TOPIC], 3)) == 1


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
        self.response_models.append(response_model)
        self.user_prompts.append(str(messages[-1]["content"]))
        if response_model is FigureMcqDraftWithSolution:
            return FigureMcqDraftWithSolution(
                figure_source=self._figure_source,
                stem=self._figure_stem,
                choices=self._choices,
                solution=self._solution,
                model_answer="A",
            )
        if response_model is FigureTrueFalseDraftWithSolution:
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
        if response_model is FigureEssayDraft:
            return FigureEssayDraft(
                figure_source=self._figure_source, stem=self._figure_stem
            )
        if response_model is FigureSourceDraft:
            return FigureSourceDraft(figure_source=self._figure_source)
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
        raise AssertionError(f"unexpected response model {response_model.__name__}")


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
):
    class _Rubric:
        async def generate_rubric_for_question(self, **kwargs):
            return GeneratedRubricResult(
                question_id=kwargs["question_id"],
                raw_problem=kwargs["raw_problem"],
                solution_method=SolutionMethod(method_name="Đọc đồ thị"),
                final_answer="Đỉnh của đồ thị là (2; -1).",
            )

    pipeline = AssignmentGenerationPipeline(
        settings=Settings(
            _env_file=None,
            assignment_generation_max_retries_per_question=0,
            assignment_generation_concurrency=1,
            assignment_generation_include_solution=True,
            assignment_generation_enable_checker=checker,
            assignment_generation_enable_llm_verifier=llm_verifier,
        ),
        retrieval=_EmptyRetrieval(),
        llm=llm,  # type: ignore[arg-type]
        rubric_generator=_Rubric() if kind == QuestionKind.ESSAY else _UnusedRubric(),  # type: ignore[arg-type]
    )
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

    assert result.questions[0].visual_role == VisualRole.NONE
    assert result.questions[0].figure_source is None
    assert McqBatchDraftWithSolution not in llm.response_models
    assert "y = x^3 - 3x + 1" in result.questions[0].stem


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
            if response_model is FigureMcqDraftWithSolution:
                self._figure_source = "Một hình vẽ đẹp."
            elif response_model is FigureSourceDraft:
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
