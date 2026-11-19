"""Phase 2: taxonomy errors[] on StepEvaluation / adjudicator mapping."""

import pytest
from app.schemas.essay_grading import (
    ErrorVerificationStatus,
    MathErrorCategory,
    StepError,
    StepEvaluation,
    StepEvaluationStatus,
)
from app.services.essay_grading.llm_adjudicator import (
    LLMStepDecision,
    LLMStepErrorDraft,
)
from app.services.essay_grading.step_alignment_service import _map_step_errors
from pydantic import ValidationError


def test_step_evaluation_defaults_errors_to_empty_list() -> None:
    step = StepEvaluation(
        step_index=1,
        status=StepEvaluationStatus.CORRECT,
        feedback="Đúng",
    )
    assert step.errors == []
    assert step.teacher_verified is False


def test_step_error_rejects_unknown_code() -> None:
    with pytest.raises(ValidationError, match="whitelist"):
        StepError(
            error_id="err-1",
            error_code="NOT_A_REAL_CODE",
            category=MathErrorCategory.CALCULATION_ERROR,
            evidence="7×8=54",
        )


def test_step_error_rejects_category_mismatch() -> None:
    with pytest.raises(ValidationError, match="must use category"):
        StepError(
            error_id="err-1",
            error_code="FACTORISATION_ERROR",
            category=MathErrorCategory.CALCULATION_ERROR,
            evidence="(x-2)(x-2)",
        )


def test_map_step_errors_keeps_whitelist_drafts_with_evidence() -> None:
    decision = LLMStepDecision(
        checkpoint_step_order=2,
        status=StepEvaluationStatus.LOGIC_ERROR,
        feedback="Phân tích sai",
        student_evidence="(x-2)(x-2)",
        errors=[
            LLMStepErrorDraft(
                error_code="FACTORISATION_ERROR",
                category=MathErrorCategory.ALGEBRAIC_ERROR,
                evidence="Hai thừa số giống nhau: (x-2)(x-2)",
                expected_correction="(x-2)(x-3)",
            )
        ],
    )
    mapped = _map_step_errors(
        decision, step_index=2, status=StepEvaluationStatus.LOGIC_ERROR
    )
    assert len(mapped) == 1
    assert mapped[0].error_id == "err-s2-01"
    assert mapped[0].error_code == "FACTORISATION_ERROR"
    assert mapped[0].verification_status == ErrorVerificationStatus.AI_DETECTED


def test_map_step_errors_clears_for_consequential() -> None:
    decision = LLMStepDecision(
        checkpoint_step_order=3,
        status=StepEvaluationStatus.CONSEQUENTIAL_ERROR,
        feedback="Dây chuyền",
        consequential_error=True,
        errors=[
            LLMStepErrorDraft(
                error_code="ARITHMETIC_BASIC_ERROR",
                category=MathErrorCategory.CALCULATION_ERROR,
                evidence="2+2=5",
            )
        ],
    )
    assert (
        _map_step_errors(
            decision, step_index=3, status=StepEvaluationStatus.CONSEQUENTIAL_ERROR
        )
        == []
    )


def test_llm_decision_defaults_errors_empty() -> None:
    decision = LLMStepDecision(
        checkpoint_step_order=1,
        status=StepEvaluationStatus.CORRECT,
        feedback="Đúng",
    )
    assert decision.errors == []
