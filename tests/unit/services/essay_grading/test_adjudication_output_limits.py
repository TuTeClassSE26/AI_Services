"""Prevent runaway evidence and contradictory grading decisions."""

import pytest
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
from app.schemas.essay_grading import ExtractedStudentStep
from app.services.essay_grading.llm_adjudicator import (
    AlternativeStepAllocation,
    LLMAdjudicator,
    LLMStepDecision,
)
from pydantic import ValidationError


def test_prompt_removes_empty_ocr_formatting_without_mutating_answer():
    raw = r"\overrightarrow{AB}=(-3;-4)" + r"\text{ }" * 1500
    step = ExtractedStudentStep(step_index=1, raw_text=raw)
    method = SolutionMethod(
        method_id="M01",
        method_name="Coordinates",
        checkpoints=[SemanticCheckpoint(name="Vector", expected_outcome="(-3;-4)")],
    )
    messages = LLMAdjudicator(None)._build_prompt("Find AB", method, [step])
    assert r"\text{ }" not in messages[1]["content"]
    assert r"\overrightarrow{AB}=(-3;-4)" in messages[1]["content"]
    assert step.raw_text == raw


@pytest.mark.parametrize("flag", ["is_first_meaningful_error", "consequential_error"])
def test_correct_decision_rejects_error_flags(flag):
    with pytest.raises(ValidationError, match="cannot carry error flags"):
        LLMStepDecision(
            checkpoint_step_order=1, status="CORRECT", feedback="Đúng", **{flag: True}
        )


@pytest.mark.parametrize("field", ["student_evidence", "feedback"])
def test_decision_rejects_unbounded_output(field):
    values = dict(checkpoint_step_order=1, status="CORRECT", feedback="Đúng")
    values[field] = "x" * 601
    with pytest.raises(ValidationError):
        LLMStepDecision(**values)


def test_alternative_allocation_rejects_unbounded_evidence():
    with pytest.raises(ValidationError):
        AlternativeStepAllocation(
            student_step_index=1,
            step_name="Vector",
            relative_weight=1,
            feedback="Đúng",
            student_evidence="x" * 601,
        )
