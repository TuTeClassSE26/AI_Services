from unittest.mock import AsyncMock

import pytest
from app.pipelines.essay_grading_pipeline import EssayGradingPipeline
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
from app.schemas.essay_grading import ExtractedStudentStep, SubmissionQuestionAnswer
from app.services.essay_grading.llm_adjudicator import (
    LLMAdjudicationResponse,
    LLMAdjudicator,
)
from app.services.essay_grading.step_alignment_service import StepAlignmentService


@pytest.mark.asyncio
async def test_real_adjudicator_interface_scores_decisions_without_double_penalty():
    client = AsyncMock()
    client.create_structured_completion.return_value = LLMAdjudicationResponse(
        decisions=[
            {"checkpoint_step_order": 3, "status": "SKIPPED", "feedback": "Missing"},
            {
                "checkpoint_step_order": 1,
                "status": "CALCULATION_ERROR",
                "feedback": "Arithmetic error",
            },
            {
                "checkpoint_step_order": 2,
                "status": "CONSEQUENTIAL_ERROR",
                "feedback": "Carry over",
            },
        ],
        reasoning_summary="Arithmetic error and missing conclusion",
    )
    method = SolutionMethod(
        method_id="M",
        method_name="Method",
        checkpoints=[
            SemanticCheckpoint(
                step_order=i, name=f"Step {i}", expected_outcome="x", max_score=weight
            )
            for i, weight in enumerate([2, 5, 3], 1)
        ],
    )
    result = await StepAlignmentService(LLMAdjudicator(client)).evaluate_steps_with_llm(
        raw_problem="Solve",
        student_steps=[ExtractedStudentStep(step_index=1, raw_text="x")],
        reference_method=method,
        max_possible_score=1.0,
    )
    assert [s.step_name for s in result.step_evaluations] == [
        "Step 1",
        "Step 2",
        "Step 3",
    ]
    assert result.model_dump()["stepEvaluations"][0]["stepName"] == "Step 1"
    assert result.suggested_score == 0.5
    assert [s.deduction for s in result.step_evaluations] == [0.2, 0, 0.3]
    assert [s.is_first_meaningful_error for s in result.step_evaluations] == [
        True,
        False,
        False,
    ]
    assert [s.max_score for s in result.step_evaluations] == [0.2, 0.5, 0.3]
    assert [s.awarded_score for s in result.step_evaluations] == [0, 0.5, 0]
    assert result.step_evaluations[1].consequential_error
    client.create_structured_completion.assert_awaited_once()


@pytest.mark.asyncio
async def test_missing_decision_does_not_silently_award_full_score():
    client = AsyncMock()
    client.create_structured_completion.return_value = LLMAdjudicationResponse(
        decisions=[], reasoning_summary="OK"
    )
    method = SolutionMethod(
        method_id="M",
        method_name="Method",
        checkpoints=[
            SemanticCheckpoint(step_order=1, name="Step", expected_outcome="x")
        ],
    )
    with pytest.raises(ValueError, match="cover each"):
        await StepAlignmentService(LLMAdjudicator(client)).evaluate_steps_with_llm(
            raw_problem="Solve",
            student_steps=[],
            reference_method=method,
            max_possible_score=1,
        )


@pytest.mark.asyncio
async def test_valid_alternative_solution_retains_credit_and_requires_review():
    client = AsyncMock()
    client.create_structured_completion.return_value = LLMAdjudicationResponse(
        decisions=[
            {
                "checkpoint_step_order": 1,
                "status": "SKIPPED",
                "feedback": "Alternative proof",
            }
        ],
        is_valid_alternative_solution=True,
        overall_method_matched=False,
        reasoning_summary="Valid proof",
    )
    method = SolutionMethod(
        method_id="M",
        method_name="Method",
        checkpoints=[
            SemanticCheckpoint(step_order=1, name="Step", expected_outcome="x")
        ],
    )
    result = await StepAlignmentService(LLMAdjudicator(client)).evaluate_steps_with_llm(
        raw_problem="Solve",
        student_steps=[],
        reference_method=method,
        max_possible_score=0.75,
    )
    assert result.suggested_score == 0.75
    assert result.detected_alternative_method
    assert result.step_evaluations == []
    assert result.detected_method_id is None
    assert result.review_status == "MEDIUM_RISK_REVIEW_RECOMMENDED"


@pytest.mark.parametrize(
    "reference",
    [
        {
            "methodId": "M",
            "methodName": "Teacher",
            "keySteps": [
                {
                    "stepId": "s",
                    "stepIndex": 2,
                    "description": "Find x",
                    "expectedResult": "x=2",
                    "points": 0.75,
                }
            ],
        },
        {
            "rubricId": "r",
            "methods": [
                {
                    "methodId": "M",
                    "methodName": "Teacher",
                    "isPrimary": True,
                    "steps": [
                        {
                            "stepNumber": 2,
                            "description": "Find x",
                            "solutionKey": "x=2",
                            "maxScore": 0.75,
                        }
                    ],
                }
            ],
        },
    ],
)
def test_rabbitmq_schema_preserves_teacher_rubric(reference):
    question = SubmissionQuestionAnswer.model_validate(
        {
            "questionId": "q",
            "referenceMethod": reference,
            "studentWork": {
                "submissionId": "s",
                "questionId": "q",
                "steps": [{"stepIndex": 1, "rawText": "x=2"}],
            },
        }
    )
    method = EssayGradingPipeline._extract_solution_method(question.reference_method)
    assert method is not None
    assert method.checkpoints[0].step_order == 2
    assert method.checkpoints[0].expected_outcome == "x=2"
    assert method.checkpoints[0].max_score == 0.75


@pytest.mark.asyncio
async def test_alternative_allocates_actual_student_steps_without_rubric_matches():
    client = AsyncMock()
    client.create_structured_completion.return_value = LLMAdjudicationResponse(
        is_valid_alternative_solution=True,
        overall_method_matched=False,
        reasoning_summary="Valid alternative",
        alternative_solution_explanation="Geometry",
        alternative_step_allocations=[
            {
                "step_name": "Construction",
                "student_step_index": 7,
                "relative_weight": 0.4,
                "feedback": "Construction",
                "student_evidence": "Construct",
            },
            {
                "step_name": "Proof",
                "student_step_index": 2,
                "relative_weight": 0.6,
                "feedback": "Proof",
                "student_evidence": "Prove",
            },
        ],
    )
    method = SolutionMethod(
        method_id="M",
        method_name="Algebra",
        checkpoints=[
            SemanticCheckpoint(step_order=1, name="Algebra", expected_outcome="x")
        ],
    )
    result = await StepAlignmentService(LLMAdjudicator(client)).evaluate_steps_with_llm(
        raw_problem="Solve",
        student_steps=[
            ExtractedStudentStep(step_index=i, raw_text="proof") for i in [2, 7]
        ],
        reference_method=method,
        max_possible_score=2.5,
    )
    assert result.detected_method_id is None
    assert [s.step_index for s in result.step_evaluations] == [7, 2]
    assert [s.step_name for s in result.step_evaluations] == ["Construction", "Proof"]
    assert [s.max_score for s in result.step_evaluations] == [1, 1.5]
    assert (
        sum(s.awarded_score for s in result.step_evaluations) == result.suggested_score
    )
    assert all(
        s.matched_key_step_id is None and s.matched_method_id is None
        for s in result.step_evaluations
    )


@pytest.mark.asyncio
async def test_offline_adjudicator_never_grades_by_position():
    with pytest.raises(RuntimeError, match="positional"):
        await StepAlignmentService().evaluate_steps_tiered(
            raw_problem="Solve",
            student_steps=[ExtractedStudentStep(step_index=1, raw_text="wrong")],
            reference_method=SolutionMethod(method_id="M", method_name="Method"),
            max_possible_score=1,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "indices,weights",
    [([1, 1], [0.5, 0.5]), ([1, 9], [0.5, 0.5]), ([1, 2], [0.3, 0.3])],
)
async def test_invalid_alternative_allocations_are_rejected(indices, weights):
    client = AsyncMock()
    client.create_structured_completion.return_value = LLMAdjudicationResponse(
        is_valid_alternative_solution=True,
        reasoning_summary="Proof",
        alternative_step_allocations=[
            {
                "step_name": "Proof",
                "student_step_index": i,
                "relative_weight": w,
                "feedback": "Proof",
                "student_evidence": "x",
            }
            for i, w in zip(indices, weights, strict=True)
        ],
    )
    with pytest.raises(ValueError, match="allocation"):
        await StepAlignmentService(LLMAdjudicator(client)).evaluate_steps_with_llm(
            raw_problem="Solve",
            student_steps=[
                ExtractedStudentStep(step_index=i, raw_text="x") for i in [1, 2]
            ],
            reference_method=SolutionMethod(method_id="M", method_name="Method"),
            max_possible_score=1,
        )
