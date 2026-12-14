"""Tests for EssayGradingPipeline orchestrating RAG + Rubric generation + step alignment."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from app.pipelines.essay_grading_pipeline import EssayGradingInput, EssayGradingPipeline
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
from app.schemas.essay_grading import (
    EssayGradingResult,
    ExtractedStudentStep,
    LessonContext,
    ReviewRiskLevel,
    StepEvaluation,
    StepEvaluationStatus,
    VerifierType,
)
from app.services.essay_grading.rubric_generator import GeneratedRubricResult
from app.services.essay_grading.step_alignment_service import StepAlignmentService


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "steps", [[], [ExtractedStudentStep(step_index=1, raw_text=" \n ", confidence=1.0)]]
)
@pytest.mark.parametrize("batch", [False, True])
async def test_empty_student_work_never_calls_providers(steps, batch):
    from app.core.exceptions import GradingValidationError

    alignment, retrieval, generator = AsyncMock(), AsyncMock(), AsyncMock()
    pipeline = EssayGradingPipeline(alignment, retrieval, generator)
    empty = EssayGradingInput("submission", "question", "Problem", steps)
    valid = EssayGradingInput(
        "other",
        "question",
        "Problem",
        [ExtractedStudentStep(step_index=1, raw_text="x=2", confidence=1.0)],
    )
    with pytest.raises(GradingValidationError, match="Student work is empty"):
        if batch:
            await pipeline.grade_submission_batch([valid, empty])
        else:
            await pipeline.grade_single_question(empty)
    alignment.evaluate_steps_tiered.assert_not_called()
    retrieval.retrieve_reference_rubrics.assert_not_called()
    generator.generate_rubric_for_question.assert_not_called()


@pytest.fixture
def mock_step_alignment_service():
    service = MagicMock()
    service.evaluate_steps_tiered = AsyncMock()
    return service


@pytest.fixture
def mock_retrieval_service():
    service = MagicMock()
    service.retrieve_reference_rubrics = AsyncMock(return_value=[])
    return service


@pytest.fixture
def mock_rubric_generator():
    generator = MagicMock()
    generator.generate_rubric_for_question = AsyncMock()
    generator.save_rubric_to_database = AsyncMock()
    return generator


@pytest.fixture
def sample_grading_result():
    return EssayGradingResult(
        submission_id="sub_01",
        question_id="q_01",
        reference_id="REF_01",
        reference_version=1,
        total_score=1.0,
        suggested_score=1.0,
        max_possible_score=1.0,
        score_percentage=100.0,
        step_evaluations=[
            StepEvaluation(
                step_index=1,
                matched_checkpoint_id="CP01",
                awarded_score=1.0,
                max_score=1.0,
                status=StepEvaluationStatus.CORRECT,
                explanation="Tốt",
                feedback="Bước làm chính xác",
                verifier_used=VerifierType.DETERMINISTIC_ALGEBRA,
            )
        ],
        review_risk_level=ReviewRiskLevel.LOW_RISK_READY_FOR_QUICK_APPROVAL,
    )


@pytest.mark.asyncio
async def test_essay_grading_pipeline_with_teacher_rubric(
    mock_step_alignment_service,
    mock_retrieval_service,
    mock_rubric_generator,
    sample_grading_result,
):
    """Pipeline uses teacher rubric directly without RAG fallback when provided."""
    mock_step_alignment_service.evaluate_steps_tiered.return_value = (
        sample_grading_result
    )

    pipeline = EssayGradingPipeline(
        step_alignment_service=mock_step_alignment_service,
        retrieval_service=mock_retrieval_service,
        rubric_generator=mock_rubric_generator,
    )

    teacher_method = SolutionMethod(
        method_id="M_TEACHER",
        method_name="Barem GV",
        checkpoints=[
            SemanticCheckpoint(step_order=1, name="Bước 1", expected_outcome="x=1")
        ],
    )

    inp = EssayGradingInput(
        submission_id="sub_01",
        question_id="q_01",
        raw_problem="Giải pt x=1",
        student_steps=[
            ExtractedStudentStep(step_index=1, raw_text="x=1", confidence=1.0)
        ],
        max_possible_score=1.0,
        reference_method=teacher_method,
        lesson_context=LessonContext(
            lesson_id="L01", lesson_title="Phương trình bậc nhất"
        ),
    )

    result = await pipeline.grade_single_question(inp)

    assert result.suggested_score == 1.0
    assert result.is_auto_generated_rubric is False
    assert result.lesson_context.lesson_title == "Phương trình bậc nhất"
    mock_step_alignment_service.evaluate_steps_tiered.assert_awaited_once()
    mock_rubric_generator.generate_rubric_for_question.assert_not_awaited()


@pytest.mark.asyncio
async def test_essay_grading_pipeline_fallback_rag_synthesis(
    mock_step_alignment_service,
    mock_retrieval_service,
    mock_rubric_generator,
    sample_grading_result,
):
    """Pipeline triggers RAG + LLM rubric synthesis when no teacher rubric is present."""
    mock_step_alignment_service.evaluate_steps_tiered.return_value = (
        sample_grading_result
    )

    gen_method = SolutionMethod(
        method_id="M_RAG",
        method_name="Barem RAG",
        checkpoints=[
            SemanticCheckpoint(step_order=1, name="Bước 1 RAG", expected_outcome="x=2")
        ],
    )
    mock_rubric_generator.generate_rubric_for_question.return_value = (
        GeneratedRubricResult(
            question_id="q_02",
            raw_problem="Giải phương trình x=2",
            solution_method=gen_method,
        )
    )

    pipeline = EssayGradingPipeline(
        step_alignment_service=mock_step_alignment_service,
        retrieval_service=mock_retrieval_service,
        rubric_generator=mock_rubric_generator,
    )

    inp = EssayGradingInput(
        submission_id="sub_02",
        question_id="q_02",
        raw_problem="Giải phương trình x=2",
        student_steps=[
            ExtractedStudentStep(step_index=1, raw_text="x=2", confidence=1.0)
        ],
        max_possible_score=1.0,
        reference_method=None,
        lesson_context=LessonContext(
            lesson_id="L02", lesson_title="Phương trình bậc hai"
        ),
    )

    result = await pipeline.grade_single_question(inp)

    assert result.is_auto_generated_rubric is True
    assert "Chưa có barem chính thức" in (result.warning_message or "")
    mock_rubric_generator.generate_rubric_for_question.assert_awaited_once()
    mock_rubric_generator.save_rubric_to_database.assert_not_awaited()


def test_extract_solution_method_from_rubric_dto_steps():
    """Verify RubricDto payload with steps (checkpoints=[]) is parsed properly into SolutionMethod with checkpoints."""
    rubric_dto_dict = {
        "rubricId": "r_100",
        "questionId": "q_100",
        "steps": [
            {
                "stepNumber": 1,
                "description": "Biến đổi phương trình",
                "solutionKey": "x^2 = 4",
                "maxScore": 4.0,
            },
            {
                "stepNumber": 2,
                "description": "Kết luận nghiệm",
                "solutionKey": "x = 2 hoặc x = -2",
                "maxScore": 6.0,
            },
        ],
    }

    method = EssayGradingPipeline._extract_solution_method(rubric_dto_dict)

    assert method is not None
    assert len(method.checkpoints) == 2
    assert method.checkpoints[0].name == "Biến đổi phương trình"
    assert method.checkpoints[0].expected_outcome == "x^2 = 4"
    assert method.checkpoints[0].max_score == 4.0
    assert method.checkpoints[1].max_score == 6.0


def test_calculate_step_max_scores_custom_max_scores():
    """Verify calculate_step_max_scores preserves 4-6 point split instead of 5-5 equal split."""
    cps = [
        SemanticCheckpoint(
            step_order=1, name="Step 1", expected_outcome="A", max_score=4.0
        ),
        SemanticCheckpoint(
            step_order=2, name="Step 2", expected_outcome="B", max_score=6.0
        ),
    ]

    scores = StepAlignmentService.calculate_step_max_scores(
        cps, max_possible_score=10.0
    )

    assert scores == [4.0, 6.0]


@pytest.mark.asyncio
async def test_batch_with_return_exceptions_isolates_failing_question():
    import asyncio

    pipeline = EssayGradingPipeline(AsyncMock(), AsyncMock(), AsyncMock())
    steps = [ExtractedStudentStep(step_index=1, raw_text="x=2", confidence=1.0)]
    inputs = [
        EssayGradingInput("s", "q1", "Problem", steps),
        EssayGradingInput("s", "q2", "Problem", steps),
    ]
    sentinel = object()

    async def fake_grade(grading_input):
        if grading_input.question_id == "q2":
            raise TimeoutError("LLM timed out")
        return sentinel

    pipeline.grade_single_question = fake_grade  # type: ignore[method-assign]

    outcomes = await pipeline.grade_submission_batch(inputs, return_exceptions=True)
    assert outcomes[0] is sentinel
    assert isinstance(outcomes[1], TimeoutError)

    with pytest.raises(TimeoutError):
        await pipeline.grade_submission_batch(inputs)

    async def cancelled(_):
        raise asyncio.CancelledError

    pipeline.grade_single_question = cancelled  # type: ignore[method-assign]
    with pytest.raises(asyncio.CancelledError):
        await pipeline.grade_submission_batch(inputs, return_exceptions=True)
