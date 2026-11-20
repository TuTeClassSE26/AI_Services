from app.schemas.essay_grading import StepEvaluationStatus
from app.services.essay_grading.llm_adjudicator import LLMStepDecision
from app.services.essay_grading.step_alignment_service import _reconcile_decisions


def _d(order: int) -> LLMStepDecision:
    return LLMStepDecision(
        checkpoint_step_order=order,
        status=StepEvaluationStatus.CORRECT,
        feedback="ok",
    )


def test_missing_checkpoint_is_filled_as_ambiguous():
    result = _reconcile_decisions([_d(1), _d(3)], [1, 2, 3])
    assert [d.checkpoint_step_order for d in result] == [1, 2, 3]
    assert result[1].status == StepEvaluationStatus.AMBIGUOUS
    assert result[1].confidence == 0.0


def test_duplicates_and_unknown_orders_are_dropped():
    result = _d(1), _d(1), _d(9)
    fixed = _reconcile_decisions(list(result), [1, 2])
    assert [d.checkpoint_step_order for d in fixed] == [1, 2]
    assert fixed[1].status == StepEvaluationStatus.AMBIGUOUS


def test_model_numbering_one_to_n_is_remapped_to_rubric_orders():
    fixed = _reconcile_decisions([_d(1), _d(2), _d(3)], [0, 1, 2])
    assert [d.checkpoint_step_order for d in fixed] == [0, 1, 2]
    assert all(d.status == StepEvaluationStatus.CORRECT for d in fixed)
