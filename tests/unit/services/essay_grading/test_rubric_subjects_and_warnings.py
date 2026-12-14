"""Rubric generation: one pitfall limit, prompts fitted to each subject, self-check doubts kept as warnings."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from app.schemas.chunk import MAX_COMMON_PITFALLS
from app.services.essay_grading.rubric_generator import (
    LLMRubricCheckpointDraft,
    LLMRubricDraftOutput,
    RubricGeneratorService,
    _normalize_subject,
)


def _draft(
    outcome: str = "$5$", final: str = "$5$", pitfalls: list[str] | None = None
) -> LLMRubricDraftOutput:
    return LLMRubricDraftOutput(
        core_concept="c",
        checkpoints=[
            LLMRubricCheckpointDraft(
                step_order=1, name="Kết quả", expected_outcome=outcome
            )
        ],
        final_answer=final,
        common_pitfalls=pitfalls or [],
    )


async def _generate(problem: str, drafts: list[LLMRubricDraftOutput], **kwargs):
    retrieval = MagicMock()
    retrieval.retrieve_reference_rubrics = AsyncMock(return_value=[])
    llm = MagicMock()
    llm.create_structured_completion = AsyncMock(side_effect=drafts)
    result = await RubricGeneratorService(retrieval, llm).generate_rubric_for_question(
        raw_problem=problem, max_score=2.0, **kwargs
    )
    system_prompt = llm.create_structured_completion.await_args_list[0].kwargs[
        "messages"
    ][0]["content"]
    user_prompt = llm.create_structured_completion.await_args_list[0].kwargs[
        "messages"
    ][1]["content"]
    return result, system_prompt, user_prompt, llm


# --- Item 7: one limit for common pitfalls ---------------------------------------------------------


@pytest.mark.asyncio
async def test_generated_pitfalls_follow_the_shared_limit():
    pitfalls = [f"Lỗi {i}" for i in range(7)]
    result, system_prompt, _, _ = await _generate(
        "Tính $2 + 3$.", [_draft(pitfalls=pitfalls)]
    )
    assert result.common_pitfalls == pitfalls[:MAX_COMMON_PITFALLS]
    assert MAX_COMMON_PITFALLS == 5
    assert "đề nhiều ý a), b), c) tối đa 5" in system_prompt


# --- Item 8: prompts fitted to the subject ----------------------------------------------------------


@pytest.mark.asyncio
async def test_literature_prompt_builds_an_outline_not_a_calculation():
    _, system_prompt, user_prompt, _ = await _generate(
        "Viết đoạn văn khoảng 200 chữ trình bày suy nghĩ về lòng biết ơn.",
        [
            _draft(
                outcome="Nêu được ý nghĩa của lòng biết ơn",
                final="Đáp án mở: đoạn văn đủ ý",
            )
        ],
        subject="Ngữ văn",
        grade=9,
    )
    assert "QUY ƯỚC CHẤM RIÊNG MÔN NGỮ VĂN" in system_prompt
    assert "NGUYÊN TẮC LẬP ĐÁP ÁN" in system_prompt
    assert "NGUYÊN TẮC TỰ GIẢI CHÍNH XÁC" not in system_prompt
    assert "Vi-ét" not in system_prompt
    assert "QUY ƯỚC CHẤM RIÊNG MÔN TOÁN" not in system_prompt
    assert "Hãy lập đáp án chính xác" in user_prompt
    assert "môn Ngữ văn lớp 9" in system_prompt


@pytest.mark.asyncio
async def test_math_prompt_keeps_the_calculation_wording():
    _, system_prompt, user_prompt, _ = await _generate(
        "Giải $x^2 - 5x + 6 = 0$.", [_draft()], subject="Toán", grade=9
    )
    assert "NGUYÊN TẮC TỰ GIẢI CHÍNH XÁC" in system_prompt
    assert "Vi-ét" in system_prompt
    assert "Hãy giải chính xác đề hiện tại" in user_prompt


@pytest.mark.asyncio
async def test_missing_subject_without_formulas_is_not_graded_as_math():
    _, system_prompt, user_prompt, _ = await _generate(
        "Trình bày nguyên nhân bùng nổ Chiến tranh thế giới thứ nhất.",
        [_draft(outcome="Nêu mâu thuẫn giữa các nước đế quốc")],
    )
    assert "chưa rõ môn" in user_prompt
    assert "QUY ƯỚC CHẤM CHUNG" in system_prompt
    assert "NGUYÊN TẮC TỰ GIẢI CHÍNH XÁC" not in system_prompt
    assert "Toán" not in user_prompt.split("ĐỀ BÀI")[0]


@pytest.mark.asyncio
async def test_missing_subject_with_formulas_stays_math():
    _, system_prompt, user_prompt, _ = await _generate(
        "Giải phương trình $2x + 1 = 5$.", [_draft(outcome="$x = 2$", final="$x = 2$")]
    )
    assert "- Môn: Toán" in user_prompt
    assert "NGUYÊN TẮC TỰ GIẢI CHÍNH XÁC" in system_prompt


@pytest.mark.parametrize(
    ("subject", "marker"),
    [
        ("Lịch sử", "NHÓM MÔN XÃ HỘI"),
        ("Tiếng Anh", "MÔN NGOẠI NGỮ"),
        ("Sinh học", "MÔN SINH HỌC"),
        ("Tin học", "MÔN TIN HỌC"),
        ("Khoa học tự nhiên", "MÔN KHOA HỌC TỰ NHIÊN"),
    ],
)
@pytest.mark.asyncio
async def test_each_subject_gets_its_own_rules(subject, marker):
    _, system_prompt, _, _ = await _generate(
        "Đề bài.", [_draft(outcome="Ý cần có")], subject=subject
    )
    assert marker in system_prompt


def test_subject_detection_without_a_subject():
    assert _normalize_subject(None, "Tính $\\frac{1}{2} + 1$") == "math"
    assert _normalize_subject("", "Phân tích nhân vật ông Hai") == "generic"


# --- Item 9: a remaining self-check doubt does not fail the question ----------------------------------


_WRONG_NORM = "$|\\vec{u}| = \\sqrt{(3)^2 + (4)^2} = \\sqrt{24}$"


@pytest.mark.asyncio
async def test_unfixed_arithmetic_doubt_keeps_the_draft_with_a_warning():
    result, _, _, llm = await _generate(
        "Cho $\\vec{u} = (3; 4)$. Tính $|\\vec{u}|$.",
        [
            _draft(outcome=_WRONG_NORM, final="$\\sqrt{24}$"),
            _draft(outcome=_WRONG_NORM, final="$\\sqrt{24}$"),
        ],
    )
    assert llm.create_structured_completion.await_count == 2
    assert result.solution_method.checkpoints
    assert any("độ dài vectơ" in warning for warning in result.review_warnings)
    assert not result.is_official


@pytest.mark.asyncio
async def test_fixed_rubric_has_no_warning():
    fixed = "$|\\vec{u}| = \\sqrt{(3)^2 + (4)^2} = \\sqrt{25} = 5$"
    result, _, _, _ = await _generate(
        "Cho $\\vec{u} = (3; 4)$. Tính $|\\vec{u}|$.",
        [
            _draft(outcome=_WRONG_NORM, final="$\\sqrt{24}$"),
            _draft(outcome=fixed, final="$5$"),
        ],
    )
    assert result.review_warnings == []


@pytest.mark.asyncio
async def test_warnings_reach_generated_assignment_essays():
    from app.schemas.assignment_generation import GeneratedEssay

    assert "review_warnings" in GeneratedEssay.model_fields
