"""Common pitfalls reach the grader: generated with the rubric, carried by the backend, read by the adjudicator.

"Lưu ý khi chấm" (grading_notes) was removed: acceptance conditions now live in each checkpoint's expected_outcome.
"""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from app.pipelines.essay_grading_pipeline import EssayGradingPipeline
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
from app.schemas.essay_grading_http import SingleQuestionGradingRequest
from app.services.essay_grading.llm_adjudicator import LLMAdjudicator
from app.services.essay_grading.rubric_generator import (
    LLMRubricCheckpointDraft,
    LLMRubricDraftOutput,
    RubricGeneratorService,
)


def _grading_request(reference_method: dict) -> SingleQuestionGradingRequest:
    return SingleQuestionGradingRequest.model_validate(
        {
            "submission_id": str(uuid4()),
            "question_id": str(uuid4()),
            "raw_problem": "Đề",
            "student_steps": [],
            "reference_method": reference_method,
        }
    )


@pytest.mark.parametrize("key", ["commonPitfalls", "common_pitfalls"])
def test_backend_reference_carries_pitfalls(key):
    request = _grading_request(
        {
            "checkpoints": [{"step_order": 1, "name": "a", "expected_outcome": "b"}],
            key: ["  Quên đổi chiều bất đẳng thức ", "", 3],
        }
    )
    assert request.reference_method.common_pitfalls == ["Quên đổi chiều bất đẳng thức"]


def test_old_grading_notes_in_reference_are_ignored():
    request = _grading_request(
        {
            "checkpoints": [{"step_order": 1, "name": "a"}],
            "gradingNotes": ["cũ"],
            "commonPitfalls": None,
        }
    )
    assert request.reference_method.common_pitfalls == []
    assert "grading_notes" not in request.reference_method.model_dump()


def test_worker_reference_with_methods_keeps_root_pitfalls():
    method = EssayGradingPipeline._extract_solution_method(
        {
            "commonPitfalls": ["Quên ĐKXĐ"],
            "methods": [
                {
                    "isPrimary": True,
                    "checkpoints": [
                        {"step_order": 1, "name": "a", "expected_outcome": "b"}
                    ],
                }
            ],
        }
    )
    assert method is not None
    assert method.common_pitfalls == ["Quên ĐKXĐ"]


def test_worker_reference_from_backend_steps_keeps_pitfalls():
    method = EssayGradingPipeline._extract_solution_method(
        {
            "commonPitfalls": ["Quên ĐKXĐ"],
            "steps": [{"stepNumber": 1, "description": "a", "maxScore": 1}],
        }
    )
    assert method is not None
    assert method.common_pitfalls == ["Quên ĐKXĐ"]


def _method(pitfalls: list[str]) -> SolutionMethod:
    return SolutionMethod(
        method_id="M01",
        method_name="Chuẩn",
        checkpoints=[
            SemanticCheckpoint(step_order=1, name="Giải", expected_outcome="$x=6$")
        ],
        common_pitfalls=pitfalls,
    )


def test_adjudicator_prompt_includes_pitfalls_only_when_present():
    adjudicator = LLMAdjudicator(llm_client=MagicMock())

    with_pitfalls = adjudicator._build_prompt(
        "Đề", _method(["Quên loại nghiệm $x=-1$"]), []
    )[0]["content"]
    without_pitfalls = adjudicator._build_prompt("Đề", _method([]), [])[0]["content"]

    assert "LỖI SAI HAY GẶP CỦA HỌC SINH" in with_pitfalls
    assert "- Quên loại nghiệm $x=-1$" in with_pitfalls
    assert "CHỈ kết luận học sinh mắc lỗi khi thấy bằng chứng" in with_pitfalls
    assert "LỖI SAI HAY GẶP CỦA HỌC SINH" not in without_pitfalls
    assert "LƯU Ý KHI CHẤM" not in with_pitfalls


@pytest.mark.asyncio
async def test_generator_no_longer_asks_for_grading_notes():
    retrieval = MagicMock()
    retrieval.retrieve_reference_rubrics = AsyncMock(return_value=[])
    llm = MagicMock()
    llm.create_structured_completion = AsyncMock(
        return_value=LLMRubricDraftOutput(
            core_concept="Phương trình",
            final_answer="$x = 6$",
            checkpoints=[
                LLMRubricCheckpointDraft(
                    step_order=1, name="Giải", expected_outcome="$x = 6$"
                )
            ],
            common_pitfalls=["Quên loại nghiệm $x = 1$"],
        )
    )

    result = await RubricGeneratorService(retrieval, llm).generate_rubric_for_question(
        raw_problem=r"Giải phương trình $\sqrt{x+3} = x - 3$."
    )

    assert result.common_pitfalls == ["Quên loại nghiệm $x = 1$"]
    assert "gradingNotes" not in result.model_dump(by_alias=True)
    system_prompt = llm.create_structured_completion.await_args.kwargs["messages"][0][
        "content"
    ]
    assert "`grading_notes`" not in system_prompt
    assert "`common_pitfalls`" in system_prompt


_GRADE_MARKERS = {
    9: "VÍ DỤ CÁCH CHIA MỐC THƯỜNG GẶP Ở LỚP 9",
    10: "VÍ DỤ CÁCH CHIA MỐC THƯỜNG GẶP Ở LỚP 10",
    11: "VÍ DỤ CÁCH CHIA MỐC THƯỜNG GẶP Ở LỚP 11",
    12: "VÍ DỤ CÁCH CHIA MỐC THƯỜNG GẶP Ở LỚP 12",
}
_EXCEPTION_MARKER = "TRƯỜNG HỢP NGOÀI CÁC VÍ DỤ TRÊN"


async def _math_system_prompt(grade: int | None, subject: str = "Toán") -> str:
    retrieval = MagicMock()
    retrieval.retrieve_reference_rubrics = AsyncMock(return_value=[])
    llm = MagicMock()
    llm.create_structured_completion = AsyncMock(
        return_value=LLMRubricDraftOutput(
            core_concept="c",
            final_answer="$x = 1$",
            checkpoints=[
                LLMRubricCheckpointDraft(
                    step_order=1, name="Giải", expected_outcome="$x = 1$"
                )
            ],
        )
    )
    await RubricGeneratorService(retrieval, llm).generate_rubric_for_question(
        raw_problem="Giải phương trình $x - 1 = 0$.", subject=subject, grade=grade
    )
    return llm.create_structured_completion.await_args.kwargs["messages"][0]["content"]


@pytest.mark.asyncio
@pytest.mark.parametrize("grade", [9, 10, 11, 12])
async def test_math_prompt_uses_only_the_question_grade_conventions(grade):
    prompt = await _math_system_prompt(grade)
    assert f"lớp {grade}" in prompt
    assert ("Trung học Cơ sở" if grade == 9 else "Trung học Phổ thông") in prompt
    assert _GRADE_MARKERS[grade] in prompt
    assert all(
        marker not in prompt for g, marker in _GRADE_MARKERS.items() if g != grade
    )
    assert "KHÔNG phải danh sách đầy đủ" in prompt
    assert _EXCEPTION_MARKER in prompt


@pytest.mark.asyncio
@pytest.mark.parametrize("grade", [None, 7])
async def test_math_prompt_without_grade_examples_still_gets_general_and_exception_rules(
    grade,
):
    prompt = await _math_system_prompt(grade)
    assert "NGUYÊN TẮC CHUNG cho MỌI dạng bài" in prompt
    assert _EXCEPTION_MARKER in prompt


@pytest.mark.asyncio
async def test_physics_prompt_has_its_own_grade_examples_not_math_ones():
    prompt = await _math_system_prompt(11, subject="Vật lý")
    assert all(marker not in prompt for marker in _GRADE_MARKERS.values())
    assert "VẬT LÝ LỚP 11" in prompt
    assert _EXCEPTION_MARKER in prompt


@pytest.mark.asyncio
async def test_subject_outside_math_physics_chemistry_has_no_grade_examples():
    prompt = await _math_system_prompt(11, subject="Sinh học")
    assert all(marker not in prompt for marker in _GRADE_MARKERS.values())
    assert "VÍ DỤ CÁCH CHIA MỐC" not in prompt


# --- Reuse of stored rubrics only for the same problem data -----------------------------------


def _stored_match(stored_problem: str):
    from app.schemas.chunk import ChunkPayload
    from app.services.essay_grading.retrieval_service import RetrievalResultItem

    payload = ChunkPayload(
        doc_id="q-stored",
        chunk_type="PARENT_DOC",
        subject="Toán",
        grade=9,
        topic="Phương trình bậc hai",
        raw_problem=stored_problem,
        core_concept="Phương trình bậc hai",
        final_answer="$x = 1$ hoặc $x = 6$",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1, name="Kết luận", expected_outcome="$x = 1$; $x = 6$"
            )
        ],
    )
    return RetrievalResultItem(
        chunk_id="q-stored_PARENT",
        doc_id="q-stored",
        chunk_type="PARENT_DOC",
        final_score=0.99,
        vector_score=0.99,
        lexical_score=0.99,
        metadata_score=1.0,
        payload=payload,
        raw_content=stored_problem,
    )


async def _generate_with_match(problem: str, stored_problem: str):
    retrieval = MagicMock()
    retrieval.retrieve_reference_rubrics = AsyncMock(
        return_value=[_stored_match(stored_problem)]
    )
    llm = MagicMock()
    llm.create_structured_completion = AsyncMock(
        return_value=LLMRubricDraftOutput(
            core_concept="c",
            final_answer="$x = 2$ hoặc $x = 5$",
            checkpoints=[
                LLMRubricCheckpointDraft(
                    step_order=1, name="Giải", expected_outcome="$x = 2$; $x = 5$"
                )
            ],
        )
    )
    result = await RubricGeneratorService(retrieval, llm).generate_rubric_for_question(
        raw_problem=problem, subject="Toán", grade=9
    )
    return result, llm


@pytest.mark.asyncio
async def test_variant_with_other_numbers_is_solved_again_not_copied():
    result, llm = await _generate_with_match(
        "Giải phương trình $x^2 - 7x + 10 = 0$.",
        "Giải phương trình $x^2 - 7x + 6 = 0$.",
    )
    llm.create_structured_completion.assert_awaited()
    assert result.final_answer == "$x = 2$ hoặc $x = 5$"
    user_prompt = llm.create_structured_completion.await_args.kwargs["messages"][1][
        "content"
    ]
    assert "x^2 - 7x + 6" in user_prompt  # still offered as a reference sample


@pytest.mark.asyncio
async def test_variant_with_other_signs_is_solved_again_not_copied():
    _, llm = await _generate_with_match(
        "Giải phương trình $x^2 + 7x + 6 = 0$.", "Giải phương trình $x^2 - 7x + 6 = 0$."
    )
    llm.create_structured_completion.assert_awaited()


@pytest.mark.asyncio
async def test_same_problem_reworded_reuses_stored_rubric():
    result, llm = await _generate_with_match(
        "Giải pt: $x^{2}-7x+6=0$", "Giải phương trình $x^2 - 7x + 6 = 0$."
    )
    llm.create_structured_completion.assert_not_awaited()
    assert result.final_answer == "$x = 1$ hoặc $x = 6$"


# --- Open answers and optional steps -----------------------------------------------------------


@pytest.mark.asyncio
async def test_generator_prompt_explains_open_answers():
    prompt = await _math_system_prompt(10)
    assert "ĐỀ MỞ" in prompt
    assert "Đáp án mở:" in prompt


def test_open_answer_is_not_compared_with_last_step():
    from app.services.essay_grading.rubric_generator import (
        LLMRubricSynthesisOutput,
        validate_rubric_consistency,
    )

    rubric = LLMRubricSynthesisOutput(
        core_concept="c",
        final_answer="Đáp án mở: mọi $m > 2$. VD: $m = 3$",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1, name="Chọn m", expected_outcome="Mọi $m > 2$, VD: $m = 5$"
            )
        ],
    )
    assert validate_rubric_consistency(rubric) == []


def test_review_prompt_accepts_open_answers():
    from app.services.assignment_generation.llm_review_fix import _ESSAY_SYSTEM

    assert "Đáp án mở:" in _ESSAY_SYSTEM


def test_adjudicator_prompt_marks_optional_steps_and_explains_them():
    adjudicator = LLMAdjudicator(llm_client=MagicMock())
    method = SolutionMethod(
        method_id="M01",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="ĐKXĐ",
                expected_outcome="$x \\ge 0$",
                is_mandatory=False,
            ),
            SemanticCheckpoint(step_order=2, name="Giải", expected_outcome="$x = 1$"),
        ],
    )
    prompt = adjudicator._build_prompt("Đề", method, [])[0]["content"]
    assert "[ĐKXĐ]: Kỳ vọng đạt được -> $x \\ge 0$ (Không bắt buộc)" in prompt
    assert "[Giải]: Kỳ vọng đạt được -> $x = 1$ (Bắt buộc)" in prompt
    assert "MỐC KHÔNG BẮT BUỘC" in prompt
    assert "MỐC ĐỀ MỞ" in prompt


# --- Unknown grade and question size ------------------------------------------------------------


@pytest.mark.asyncio
async def test_unknown_grade_is_not_assumed_to_be_grade_10():
    prompt = await _math_system_prompt(None)
    user_prompt_marker = "chưa rõ lớp"
    assert "lớp 10" not in prompt.lower().split("ví dụ cách chia mốc")[0]
    assert all(marker not in prompt for marker in _GRADE_MARKERS.values())
    assert _EXCEPTION_MARKER in prompt

    retrieval = MagicMock()
    retrieval.retrieve_reference_rubrics = AsyncMock(return_value=[])
    llm = MagicMock()
    llm.create_structured_completion = AsyncMock(
        return_value=LLMRubricDraftOutput(
            core_concept="c",
            final_answer="$x = 1$",
            checkpoints=[
                LLMRubricCheckpointDraft(
                    step_order=1, name="Giải", expected_outcome="$x = 1$"
                )
            ],
        )
    )
    await RubricGeneratorService(retrieval, llm).generate_rubric_for_question(
        raw_problem="Giải $x - 1 = 0$."
    )
    messages = llm.create_structured_completion.await_args.kwargs["messages"]
    assert user_prompt_marker in messages[1]["content"]
    assert retrieval.retrieve_reference_rubrics.await_args.kwargs["grade"] is None


def test_lesson_context_without_grade_stays_unknown():
    from app.schemas.essay_grading import LessonContext

    assert LessonContext.model_validate({"lessonTitle": "Bài 1"}).grade is None
    assert LessonContext.model_validate({"gradeLevel": 11}).grade == 11


@pytest.mark.parametrize(
    ("grade", "level"),
    [
        (3, "Tiểu học"),
        (6, "Trung học Cơ sở"),
        (9, "Trung học Cơ sở"),
        (10, "Trung học Phổ thông"),
        (None, None),
        (13, None),
    ],
)
def test_education_level(grade, level):
    from app.services.essay_grading.rubric_generator import _education_level

    assert _education_level(grade) == level


@pytest.mark.parametrize(
    ("max_score", "total_score", "expected"),
    [
        (1, 10, "Câu vừa"),
        (2, 20, "Câu vừa"),  # same share as 1 of 10
        (10, 100, "Câu vừa"),
        (30, 100, "Câu lớn"),
        (
            0.5,
            None,
            "Câu nhỏ",
        ),  # no total: a score up to 10 is read on the 10-point scale
        (25, None, "Chưa rõ tỷ trọng"),  # no total and not on a 10-point scale
        (10, 10, "Chưa rõ tỷ trọng"),  # the question is the whole assignment
        (0, 10, "Chưa rõ tỷ trọng"),
    ],
)
def test_question_scale_hint_uses_share_of_assignment(max_score, total_score, expected):
    from app.services.essay_grading.rubric_generator import _question_scale_hint

    assert _question_scale_hint(max_score, total_score).startswith(expected)


def test_generate_rubric_request_carries_total_score():
    from app.schemas.essay_grading_http import GenerateRubricRequest

    request = GenerateRubricRequest.model_validate(
        {"questionContent": "Đề", "maxScore": 2, "totalScore": 20}
    )
    assert request.total_score == 20
