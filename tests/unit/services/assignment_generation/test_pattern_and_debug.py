"""Tests for pattern fingerprints, diversity gate, and debug dump."""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

import pytest
from app.core.config import Settings
from app.schemas.assignment_generation import (
    Difficulty,
    GeneratedMcq,
    McqChoice,
    QuestionKind,
    VerificationStatus,
)
from app.services.assignment_generation import llm_independent_verifier as verifier_mod
from app.services.assignment_generation.debug_trace import (
    AssignmentGenDebugTrace,
    TracingStructuredLLM,
    _safe_job_filename,
)
from app.services.assignment_generation.generators import (
    RetryConstraints,
    _constraint_block,
)
from app.services.assignment_generation.llm_independent_verifier import (
    _ESSAY_SYSTEM,
    _SYSTEM,
)
from app.services.assignment_generation.pattern_fingerprint import (
    SAME_PROBLEM_PATTERN,
    pattern_fingerprint,
    patterns_similar,
)
from app.services.assignment_generation.quality_gate import (
    STEM_HAS_NO_TASK,
    check_question_quality,
    flag_in_assignment_pattern_collisions,
)
from pydantic import BaseModel


def _mcq(stem: str, sequence: int = 1) -> GeneratedMcq:
    return GeneratedMcq(
        sequence=sequence,
        question_type=QuestionKind.MCQ,
        stem=stem,
        difficulty=Difficulty.EASY,
        score=1.0,
        verification_status=VerificationStatus.PASSED,
        reject_reasons=[],
        retrieved_chunk_ids=[],
        choices=[
            McqChoice(label="A", content="1"),
            McqChoice(label="B", content="2"),
            McqChoice(label="C", content="3"),
            McqChoice(label="D", content="4"),
        ],
        correct_labels=["A"],
    )


def test_pattern_fingerprint_ignores_numbers() -> None:
    a = "Viết phương trình đường thẳng đi qua điểm A(2; 1) và song song với d: 3x+4y-12=0."
    b = "Viết phương trình đường thẳng đi qua điểm M(5; 7) và song song với d: 2x+y-1=0."
    assert patterns_similar(a, b)
    assert pattern_fingerprint(a) != ""


def test_pattern_fingerprint_distinguishes_different_forms() -> None:
    parallel = "Viết phương trình đường thẳng đi qua A(1;2) và song song với d."
    circle = "Điểm B(-1; 5) có thuộc đường tròn (C):(x+3)^2+(y-1)^2=16 không?"
    assert not patterns_similar(parallel, circle)


def test_flag_same_problem_pattern() -> None:
    q1 = _mcq(
        "Tìm phương trình đường thẳng qua P(1;2) song song với d: 4x+3y-12=0.",
        sequence=1,
    )
    q2 = _mcq(
        "Tìm phương trình đường thẳng qua M(3;4) song song với d: 2x+y-6=0.",
        sequence=2,
    )
    q3 = _mcq(
        "Cho parabol y^2=8x. Tìm tham số p và tiêu điểm.",
        sequence=3,
    )
    flag_in_assignment_pattern_collisions([q1, q2, q3])
    assert SAME_PROBLEM_PATTERN in q2.reject_reasons
    assert q2.verification_status == VerificationStatus.NEEDS_REVIEW
    assert SAME_PROBLEM_PATTERN not in q3.reject_reasons
    assert q3.verification_status == VerificationStatus.PASSED


def test_constraint_block_includes_lock_and_avoid() -> None:
    block = _constraint_block(
        RetryConstraints(
            locked_concept="Đường thẳng song song ax+by+c'=0",
            locked_fingerprint="viet phuong trinh ...",
            avoid_patterns=("pattern a", "pattern b"),
            prior_reject_reasons=("llm_verifier_conflict",),
        )
    )
    assert "Concept/method phải giữ" in block
    assert "pattern a" in block
    assert "llm_verifier_conflict" in block
    assert "một trong bốn lựa chọn A–D" in block


def test_stem_viet_phuong_trinh_has_task() -> None:
    stem = (
        "Viết phương trình tổng quát của đường thẳng đi qua điểm $M(2,-3)$ "
        "và song song với đường thẳng $d:3x-2y+5=0$."
    )
    reasons = check_question_quality(stem, source_problems=[])
    assert STEM_HAS_NO_TASK not in reasons


def test_verifier_system_requires_concrete_calc() -> None:
    assert "concrete calculation" in _SYSTEM or "substitution" in _SYSTEM
    assert "THIS stem" in _ESSAY_SYSTEM or "standard formulas" in _ESSAY_SYSTEM


def test_review_fix_prompt_asks_to_correct() -> None:
    from app.services.assignment_generation import llm_review_fix as fix_mod

    source = Path(fix_mod.__file__).read_text(encoding="utf-8")
    assert "is_correct=true" in source
    assert "corrected" in source.lower()


def test_essay_prompt_prefers_consistency_with_stem() -> None:
    source = Path(verifier_mod.__file__).read_text(encoding="utf-8")
    assert "answer_consistent=false only if" in source
    assert "standard method" in source


def test_safe_job_filename_accepts_uuid() -> None:
    job_uuid = uuid.UUID("972625b7-844b-4efa-aeff-e37e34f4ffa0")
    assert _safe_job_filename(job_uuid) == "972625b7-844b-4efa-aeff-e37e34f4ffa0"
    assert _safe_job_filename("job-abc") == "job-abc"


def test_debug_trace_writes_json(tmp_path: Path) -> None:
    settings = Settings(
        assignment_generation_debug=True,
        assignment_generation_debug_dir=str(tmp_path),
        openai_api_key="test",
    )
    job_uuid = uuid.UUID("972625b7-844b-4efa-aeff-e37e34f4ffa0")
    trace = AssignmentGenDebugTrace.maybe_create(settings, job_id=job_uuid)
    assert trace is not None
    assert trace.job_id == str(job_uuid)
    trace.record_turn(
        phase="batch_mcq",
        messages=[
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "user body"},
        ],
        response=_Dummy(ok=True),
        input_tokens=10,
        output_tokens=5,
    )
    trace.set_final_questions([_mcq("Tìm nghiệm của x=1.")])
    path = trace.flush()
    assert path is not None
    assert path.exists()
    assert path.name == f"{job_uuid}.json"
    text = path.read_text(encoding="utf-8")
    assert str(job_uuid) in text
    assert "final_questions" in text
    assert "user body" in text


@pytest.mark.asyncio
async def test_tracing_llm_records_turn() -> None:
    class Inner:
        async def create_structured_completion(
            self,
            messages: list[dict[str, object]],
            response_model: type[BaseModel],
            model: str | None = None,
            temperature: float = 0.0,
        ) -> BaseModel:
            del messages, response_model, model, temperature
            return _Dummy(ok=True)

    trace = AssignmentGenDebugTrace(
        job_id="x",
        model="gpt-4o-mini",
        debug_dir=Path("."),
        enabled=True,
    )
    llm = TracingStructuredLLM(Inner(), trace, default_phase="verify")
    result = await llm.create_structured_completion(
        [{"role": "user", "content": "hi"}],
        _Dummy,
    )
    assert isinstance(result, _Dummy)
    assert len(trace.turns) == 1
    assert trace.turns[0]["phase"] == "verify"


@pytest.mark.asyncio
async def test_tracing_llm_keeps_sequence_per_concurrent_task() -> None:
    class Inner:
        async def create_structured_completion(
            self,
            messages: list[dict[str, object]],
            response_model: type[BaseModel],
            model: str | None = None,
            temperature: float = 0.0,
        ) -> BaseModel:
            del messages, response_model, model, temperature
            await asyncio.sleep(0.01)
            return _Dummy(ok=True)

    trace = AssignmentGenDebugTrace(
        job_id="race",
        model="gpt-4o-mini",
        debug_dir=Path("."),
        enabled=True,
    )
    llm = TracingStructuredLLM(Inner(), trace, default_phase="verify")

    async def call(sequence: int) -> None:
        llm.phase = "rubric_essay"
        llm.sequence = sequence
        await llm.create_structured_completion(
            [{"role": "user", "content": f"stem {sequence}"}],
            _Dummy,
        )

    await asyncio.gather(call(4), call(6))
    by_user = {turn["user"]: turn["sequence"] for turn in trace.turns}
    assert by_user["stem 4"] == 4
    assert by_user["stem 6"] == 6


class _Dummy(BaseModel):
    ok: bool = True
