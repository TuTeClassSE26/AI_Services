"""Alternative solution methods: generated with the rubric, carried to the grader, graded by the one the student used."""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from app.pipelines.essay_grading_pipeline import EssayGradingPipeline
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
from app.schemas.essay_grading import ExtractedStudentStep
from app.schemas.essay_grading_http import SingleQuestionGradingRequest
from app.services.essay_grading.llm_adjudicator import (
    LLMAdjudicationResponse,
    LLMAdjudicator,
)
from app.services.essay_grading.rubric_generator import (
    LLMAlternativeMethodDraft,
    LLMRubricCheckpointDraft,
    LLMRubricDraftOutput,
    RubricGeneratorService,
)
from app.services.essay_grading.step_alignment_service import StepAlignmentService


def _cp(
    order: int, name: str, outcome: str, weight: int = 1
) -> LLMRubricCheckpointDraft:
    return LLMRubricCheckpointDraft(
        step_order=order, name=name, expected_outcome=outcome, weight_units=weight
    )


async def _generate(draft: LLMRubricDraftOutput, max_score: float = 2.0):
    retrieval = MagicMock()
    retrieval.retrieve_reference_rubrics = AsyncMock(return_value=[])
    llm = MagicMock()
    llm.create_structured_completion = AsyncMock(return_value=draft)
    result = await RubricGeneratorService(retrieval, llm).generate_rubric_for_question(
        raw_problem="Cho $x^2 - 5x + 6 = 0$ có hai nghiệm $x_1, x_2$. Tính $x_1 + x_2$.",
        max_score=max_score,
    )
    return result, llm


@pytest.mark.asyncio
async def test_generated_rubric_has_scored_alternative_methods():
    result, llm = await _generate(
        LLMRubricDraftOutput(
            core_concept="Phương trình bậc hai",
            checkpoints=[
                _cp(1, "Giải phương trình", "$x = 2$ hoặc $x = 3$", 2),
                _cp(2, "Tính tổng", "$x_1 + x_2 = 5$"),
            ],
            final_answer="$5$",
            alternative_methods=[
                LLMAlternativeMethodDraft(
                    method_name="Cách 2: Định lí Vi-ét",
                    checkpoints=[
                        _cp(1, "Điều kiện có nghiệm", "$\\Delta = 1 > 0$"),
                        _cp(2, "Vi-ét", "$x_1 + x_2 = 5$"),
                    ],
                )
            ],
        )
    )
    assert [m.method_id for m in result.methods] == ["M01", "M02"]
    alternative = result.methods[1]
    assert not alternative.is_primary
    assert alternative.method_name == "Cách 2: Định lí Vi-ét"
    assert sum(cp.max_score for cp in alternative.checkpoints) == pytest.approx(2.0)
    system_prompt = llm.create_structured_completion.await_args.kwargs["messages"][0][
        "content"
    ]
    assert "`alternative_methods`" in system_prompt


@pytest.mark.asyncio
async def test_alternative_ending_on_another_value_is_dropped():
    result, _ = await _generate(
        LLMRubricDraftOutput(
            core_concept="c",
            checkpoints=[_cp(1, "Tính tổng", "$x_1 + x_2 = 5$")],
            final_answer="$5$",
            alternative_methods=[
                LLMAlternativeMethodDraft(
                    method_name="Sai", checkpoints=[_cp(1, "Vi-ét", "$x_1 + x_2 = 6$")]
                ),
                LLMAlternativeMethodDraft(
                    method_name="Đúng", checkpoints=[_cp(1, "Vi-ét", "$x_1 + x_2 = 5$")]
                ),
            ],
        )
    )
    assert [m.method_name for m in result.methods] == [
        result.methods[0].method_name,
        "Đúng",
    ]


@pytest.mark.asyncio
async def test_at_most_two_alternatives_are_kept():
    alt = LLMAlternativeMethodDraft(
        method_name="Khác", checkpoints=[_cp(1, "Kết quả", "$5$")]
    )
    result, _ = await _generate(
        LLMRubricDraftOutput(
            core_concept="c",
            checkpoints=[_cp(1, "Kết quả", "$5$")],
            final_answer="$5$",
            alternative_methods=[alt, alt, alt],
        )
    )
    assert len(result.methods) == 3


# --- Carried to the grader -------------------------------------------------------------------


def test_backend_reference_carries_alternative_methods():
    request = SingleQuestionGradingRequest.model_validate(
        {
            "submission_id": str(uuid4()),
            "question_id": str(uuid4()),
            "raw_problem": "Đề",
            "student_steps": [],
            "reference_method": {
                "method_id": "M01",
                "checkpoints": [
                    {
                        "step_order": 1,
                        "name": "a",
                        "expected_outcome": "b",
                        "max_score": 1,
                    }
                ],
                "alternative_methods": [
                    {
                        "method_id": "M02",
                        "method_name": "Cách 2",
                        "checkpoints": [
                            {
                                "step_order": 1,
                                "name": "c",
                                "expected_outcome": "d",
                                "max_score": 1,
                            }
                        ],
                    }
                ],
            },
        }
    )
    alternatives = request.reference_method.alternative_methods
    assert [(m.method_id, m.method_name) for m in alternatives] == [("M02", "Cách 2")]
    assert alternatives[0].checkpoints[0].expected_outcome == "d"


def test_backend_steps_reference_keeps_alternatives_for_http_grading():
    request = SingleQuestionGradingRequest.model_validate(
        {
            "submission_id": str(uuid4()),
            "question_id": str(uuid4()),
            "raw_problem": "Đề",
            "student_steps": [],
            "reference_method": {
                "checkpoints": [
                    {"step_order": 1, "name": "a", "expected_outcome": "b"}
                ],
                "alternative_methods": [
                    {
                        "method_id": "M02",
                        "checkpoints": [{"step_order": 1, "name": "c"}],
                    }
                ],
            },
        }
    )
    assert [m.method_id for m in request.reference_method.alternative_methods] == [
        "M02"
    ]


def test_worker_reference_from_full_rubric_keeps_other_methods():
    method = EssayGradingPipeline._extract_solution_method(
        {
            "methods": [
                {
                    "methodId": "M02",
                    "isPrimary": False,
                    "checkpoints": [
                        {"step_order": 1, "name": "vi-et", "expected_outcome": "5"}
                    ],
                },
                {
                    "methodId": "M01",
                    "isPrimary": True,
                    "checkpoints": [
                        {"step_order": 1, "name": "giải", "expected_outcome": "5"}
                    ],
                },
            ]
        }
    )
    assert method.method_id == "M01"
    assert [(m.method_id, m.is_primary) for m in method.alternative_methods] == [
        ("M02", False)
    ]


def test_worker_reference_from_backend_steps_keeps_alternatives():
    method = EssayGradingPipeline._extract_solution_method(
        {
            "steps": [{"stepNumber": 1, "description": "a", "maxScore": 1}],
            "alternative_methods": [
                {
                    "method_id": "M02",
                    "checkpoints": [
                        {"step_order": 1, "name": "c", "expected_outcome": "d"}
                    ],
                }
            ],
        }
    )
    assert [m.method_id for m in method.alternative_methods] == ["M02"]
    assert not method.alternative_methods[0].is_primary


# --- Graded by the method the student used ------------------------------------------------------


def _method_with_alternative() -> SolutionMethod:
    return SolutionMethod(
        method_id="M01",
        method_name="Giải nghiệm",
        is_primary=True,
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Giải phương trình",
                expected_outcome="$x = 2; x = 3$",
                max_score=1.0,
            ),
            SemanticCheckpoint(
                step_order=2, name="Tính tổng", expected_outcome="$5$", max_score=1.0
            ),
        ],
        alternative_methods=[
            SolutionMethod(
                method_id="M02",
                method_name="Vi-ét",
                checkpoints=[
                    SemanticCheckpoint(
                        step_order=1,
                        name="Điều kiện có nghiệm",
                        expected_outcome="$\\Delta > 0$",
                        max_score=0.5,
                    ),
                    SemanticCheckpoint(
                        step_order=2,
                        name="Áp dụng Vi-ét",
                        expected_outcome="$5$",
                        max_score=1.5,
                    ),
                ],
            )
        ],
    )


def test_adjudicator_prompt_lists_every_accepted_method():
    prompt = LLMAdjudicator(llm_client=MagicMock())._build_prompt(
        "Đề", _method_with_alternative(), []
    )[0]["content"]
    assert "[M01] Giải nghiệm (cách chính)" in prompt
    assert "[M02] Vi-ét" in prompt
    assert "[Áp dụng Vi-ét]" in prompt
    assert "`matched_method_id`" in prompt


def test_adjudicator_prompt_without_alternatives_is_unchanged():
    method = _method_with_alternative().model_copy(update={"alternative_methods": []})
    prompt = LLMAdjudicator(llm_client=MagicMock())._build_prompt("Đề", method, [])[0][
        "content"
    ]
    assert "BAREM CHUẨN - CÁC MỐC CẦN ĐẠT (Giải nghiệm)" in prompt
    assert "`matched_method_id`" not in prompt


async def _grade(response: LLMAdjudicationResponse):
    client = MagicMock()
    client.create_structured_completion = AsyncMock(return_value=response)
    return await StepAlignmentService(LLMAdjudicator(client)).evaluate_steps_with_llm(
        raw_problem="Đề",
        student_steps=[ExtractedStudentStep(step_index=1, raw_text="x1 + x2 = 5")],
        reference_method=_method_with_alternative(),
        max_possible_score=2.0,
    )


@pytest.mark.asyncio
async def test_student_using_alternative_is_scored_on_its_checkpoints():
    result = await _grade(
        LLMAdjudicationResponse(
            matched_method_id="M02",
            decisions=[
                {
                    "checkpoint_step_order": 1,
                    "status": "SKIPPED",
                    "feedback": "Thiếu điều kiện",
                },
                {"checkpoint_step_order": 2, "status": "CORRECT", "feedback": "Đúng"},
            ],
            reasoning_summary="Dùng Vi-ét",
        )
    )
    assert [s.step_name for s in result.step_evaluations] == [
        "Điều kiện có nghiệm",
        "Áp dụng Vi-ét",
    ]
    assert {s.matched_method_id for s in result.step_evaluations} == {"M02"}
    assert result.suggested_score == pytest.approx(1.5)
    assert result.detected_method_id == "M02"
    assert result.reference_id == "M01"


@pytest.mark.asyncio
async def test_unknown_or_missing_method_id_falls_back_to_primary():
    for method_id in (None, "M09"):
        result = await _grade(
            LLMAdjudicationResponse(
                matched_method_id=method_id,
                decisions=[
                    {
                        "checkpoint_step_order": 1,
                        "status": "CORRECT",
                        "feedback": "Đúng",
                    },
                    {
                        "checkpoint_step_order": 2,
                        "status": "CORRECT",
                        "feedback": "Đúng",
                    },
                ],
                reasoning_summary="OK",
            )
        )
        assert [s.step_name for s in result.step_evaluations] == [
            "Giải phương trình",
            "Tính tổng",
        ]
        assert result.suggested_score == pytest.approx(2.0)
