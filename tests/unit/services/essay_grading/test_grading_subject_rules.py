"""Grading and rubric prompts fitted to Toán/Lý/Hóa (grades 9 - 12), with an exception clause for everything else."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
from app.schemas.essay_grading import ExtractedStudentStep
from app.services.essay_grading.llm_adjudicator import (
    LLMAdjudicationResponse,
    LLMAdjudicator,
)
from app.services.essay_grading.rubric_generator import (
    LLMRubricCheckpointDraft,
    LLMRubricDraftOutput,
    RubricGeneratorService,
)
from app.services.essay_grading.step_alignment_service import StepAlignmentService

_METHOD = SolutionMethod(
    method_id="M01",
    method_name="Chuẩn",
    checkpoints=[
        SemanticCheckpoint(
            step_order=1, name="Kết quả", expected_outcome="$5$", max_score=1.0
        )
    ],
)
_EXCEPTION = "TRƯỜNG HỢP NGOÀI CÁC QUY ƯỚC TRÊN"


def _grading_prompt(
    subject: str | None, grade: int | None, problem: str = "Đề bài"
) -> str:
    return LLMAdjudicator(llm_client=MagicMock())._build_prompt(
        problem, _METHOD, [], subject=subject, grade=grade
    )[0]["content"]


@pytest.mark.parametrize(
    ("subject", "grade", "role", "rules"),
    [
        ("Toán", 9, "môn Toán lớp 9 (THCS)", "QUY ƯỚC CHẤM MÔN TOÁN"),
        ("Toán", 12, "môn Toán lớp 12 (THPT)", "QUY ƯỚC CHẤM MÔN TOÁN"),
        ("Vật lý", 10, "môn Vật lý lớp 10 (THPT)", "QUY ƯỚC CHẤM MÔN VẬT LÝ"),
        ("Hóa học", 11, "môn Hóa học lớp 11 (THPT)", "QUY ƯỚC CHẤM MÔN HÓA HỌC"),
    ],
)
def test_grading_prompt_names_the_subject_and_its_conventions(
    subject, grade, role, rules
):
    prompt = _grading_prompt(subject, grade)
    assert f"Tự luận {role}" in prompt
    assert rules in prompt
    assert _EXCEPTION in prompt
    assert "Khoa học Tự nhiên (Toán, Lý, Hóa)" not in prompt


def test_physics_grading_checks_units_and_chemistry_checks_equations():
    assert "thiếu hoặc sai đơn vị" in _grading_prompt("Vật lý", 10)
    chemistry = _grading_prompt("Hóa học", 12)
    assert "chưa cân bằng" in chemistry
    assert "$24{,}79$" in chemistry


@pytest.mark.parametrize(
    ("subject", "grade"), [("Sinh học", 11), ("Toán", 7), ("Vật lý", None)]
)
def test_other_subjects_and_grades_fall_back_to_the_exception_clause(subject, grade):
    prompt = _grading_prompt(subject, grade)
    assert _EXCEPTION in prompt
    assert f"môn {subject}" in prompt
    if subject == "Sinh học":
        assert "QUY ƯỚC CHẤM MÔN" not in prompt


def test_unknown_subject_reads_it_from_the_problem():
    prompt = _grading_prompt(None, None, "Giải $2x = 4$")
    assert "tự xác định môn từ đề bài" in prompt
    assert "QUY ƯỚC CHẤM MÔN TOÁN" in prompt


@pytest.mark.asyncio
async def test_subject_and_grade_reach_the_grading_prompt():
    client = MagicMock()
    client.create_structured_completion = AsyncMock(
        return_value=LLMAdjudicationResponse(
            decisions=[
                {"checkpoint_step_order": 1, "status": "CORRECT", "feedback": "Đúng"}
            ],
            reasoning_summary="OK",
        )
    )
    await StepAlignmentService(LLMAdjudicator(client)).evaluate_steps_tiered(
        raw_problem="Đề",
        student_steps=[ExtractedStudentStep(step_index=1, raw_text="5")],
        reference_method=_METHOD,
        max_possible_score=1.0,
        subject="Hóa học",
        grade=12,
    )
    system_prompt = client.create_structured_completion.await_args.kwargs["messages"][
        0
    ]["content"]
    assert "môn Hóa học lớp 12 (THPT)" in system_prompt
    assert "QUY ƯỚC CHẤM MÔN HÓA HỌC" in system_prompt


# --- Rubric generation: grade examples for Lý and Hóa ----------------------------------------------


async def _rubric_prompt(subject: str, grade: int | None) -> str:
    retrieval = MagicMock()
    retrieval.retrieve_reference_rubrics = AsyncMock(return_value=[])
    llm = MagicMock()
    llm.create_structured_completion = AsyncMock(
        return_value=LLMRubricDraftOutput(
            core_concept="c",
            checkpoints=[
                LLMRubricCheckpointDraft(
                    step_order=1, name="Kết quả", expected_outcome="$5$"
                )
            ],
            final_answer="$5$",
        )
    )
    await RubricGeneratorService(retrieval, llm).generate_rubric_for_question(
        raw_problem="Đề", max_score=1.0, subject=subject, grade=grade
    )
    return llm.create_structured_completion.await_args.kwargs["messages"][0]["content"]


@pytest.mark.asyncio
@pytest.mark.parametrize("subject", ["Vật lý", "Hóa học"])
@pytest.mark.parametrize("grade", [10, 11, 12])
async def test_physics_and_chemistry_rubrics_get_only_their_grade_examples(
    subject, grade
):
    prompt = await _rubric_prompt(subject, grade)
    label = "VẬT LÝ" if subject == "Vật lý" else "HÓA HỌC"
    assert f"{label} LỚP {grade}" in prompt
    assert all(
        f"{label} LỚP {other}" not in prompt for other in (10, 11, 12) if other != grade
    )
    assert "KHÔNG phải danh sách đầy đủ" in prompt
    assert "TRƯỜNG HỢP NGOÀI CÁC VÍ DỤ TRÊN" in prompt


@pytest.mark.asyncio
async def test_physics_grade_nine_uses_the_exception_clause_only():
    prompt = await _rubric_prompt("Vật lý", 9)
    assert "VÍ DỤ CÁCH CHIA MỐC" not in prompt
    assert "TRƯỜNG HỢP NGOÀI CÁC VÍ DỤ TRÊN" in prompt
