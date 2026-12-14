"""LLM review-and-fix verification; optional SymPy/rule path kept for legacy flag."""

from __future__ import annotations

from app.schemas.assignment_generation import (
    GeneratedEssay,
    GeneratedMcq,
    GeneratedTrueFalse,
    McqDraft,
    QuestionBlueprint,
    TrueFalseDraft,
    TrueFalseDraftWithSolution,
    TrueFalseStatement,
    TrueFalseStatementDraft,
    VerificationStatus,
)
from app.services.assignment_generation.figure_first import FIGURE_DATA_MARKER
from app.services.assignment_generation.llm_independent_verifier import (
    LLM_VERIFIER_CONFLICT,
    LLM_VERIFIER_UNSURE,
    StructuredLLM,
    solve_true_false_independently,
)
from app.services.assignment_generation.llm_review_fix import (
    ESSAY_STEM_INVALID,
    LLM_REVIEW_FIX_FAILED,
    review_and_fix_essay,
    review_and_fix_mcq,
)
from app.services.assignment_generation.numeric_checks import (
    ESSAY_NUMERIC_MISMATCH,
    approx_values_mismatch,
    judge_true_false_statement,
)
from app.services.assignment_generation.quality_gate import NO_COMPATIBLE_CHECKER
from app.services.assignment_generation.verifiers import (
    _mcq,
    _model_answer,
    _model_solution,
    accept_essay_unchecked,
    accept_mcq_unchecked,
    accept_true_false_unchecked,
    verify_essay,
    verify_mcq,
    verify_true_false,
)
from app.services.essay_grading.rubric_generator import GeneratedRubricResult

_LLM_FALLBACK_REASONS = frozenset(
    {
        NO_COMPATIBLE_CHECKER,
        "equation could not be parsed",
        "a choice could not be parsed",
        "equation could not be solved over the reals",
    }
)


def _needs_llm_fallback(reasons: list[str]) -> bool:
    """True when SymPy/rule could not produce a decisive key."""
    if not reasons:
        return False
    if any(reason not in _LLM_FALLBACK_REASONS for reason in reasons):
        non_fallback = [
            reason
            for reason in reasons
            if reason not in _LLM_FALLBACK_REASONS
            and not reason.startswith("statement ")
        ]
        if non_fallback:
            return False
    return any(
        reason in _LLM_FALLBACK_REASONS or reason.startswith("statement ")
        for reason in reasons
    )


def _with_model_answer_conflict(
    question: GeneratedMcq, draft: McqDraft
) -> GeneratedMcq:
    if question.reject_reasons or not question.correct_labels:
        return question
    answer = _model_answer(draft)
    if answer and answer not in question.correct_labels:
        return question.model_copy(
            update={
                "verification_status": VerificationStatus.NEEDS_REVIEW,
                "reject_reasons": ["model answer disagrees with checked key"],
            }
        )
    return question


async def _llm_mcq(
    llm: StructuredLLM,
    blueprint: QuestionBlueprint,
    draft: McqDraft,
    chunk_ids: list[str],
) -> GeneratedMcq:
    """One-shot review: keep or replace with a corrected MCQ (no unsure/conflict)."""
    fixed, gate_reasons = await review_and_fix_mcq(llm, draft)
    if fixed is None:
        return _mcq(blueprint, draft, chunk_ids, [], [LLM_REVIEW_FIX_FAILED])
    label = _model_answer(fixed)
    if gate_reasons:
        return _mcq(blueprint, fixed, chunk_ids, [label] if label else [], gate_reasons)
    return _mcq(blueprint, fixed, chunk_ids, [label], [])


async def verify_mcq_cascade(
    llm: StructuredLLM | None,
    blueprint: QuestionBlueprint,
    draft: McqDraft,
    chunk_ids: list[str],
    *,
    use_llm: bool,
    use_sympy: bool = False,
) -> GeneratedMcq:
    """Default: LLM review-and-fix. SymPy only when ``use_sympy``."""
    if use_sympy:
        question = _with_model_answer_conflict(
            verify_mcq(blueprint, draft, chunk_ids),
            draft,
        )
        if (
            not use_llm
            or llm is None
            or question.verification_status == VerificationStatus.PASSED
            or not _needs_llm_fallback(question.reject_reasons)
        ):
            return question
        return await _llm_mcq(llm, blueprint, draft, chunk_ids)

    if use_llm and llm is not None:
        return await _llm_mcq(llm, blueprint, draft, chunk_ids)
    return accept_mcq_unchecked(blueprint, draft, chunk_ids)


async def _llm_true_false(
    llm: StructuredLLM,
    blueprint: QuestionBlueprint,
    draft: TrueFalseDraft | TrueFalseDraftWithSolution,
    chunk_ids: list[str],
) -> GeneratedTrueFalse:
    drafts = [
        TrueFalseStatementDraft(id=item.id, content=item.content)
        for item in draft.statements
    ]
    solve = await solve_true_false_independently(llm, draft.stem, drafts)
    by_id = {item.id: item for item in solve.statements}
    statements: list[TrueFalseStatement] = []
    reasons: list[str] = []
    any_unsure = False
    any_conflict = False
    # The independent verdict is the key. When it disagrees with the generator's
    # model_is_correct, the verifier wins silently (model_is_correct stays for tracing),
    # except on a figure question: there both read the same hidden figure data and either
    # may misread it, so a disagreement no exact check settles goes back for regeneration.
    hidden_figure = FIGURE_DATA_MARKER in draft.stem
    for item in draft.statements:
        verdict = by_id.get(item.id)
        checked = judge_true_false_statement(item.content)
        if checked is not None:
            llm_correct = checked
        elif (
            solve.unsure
            or verdict is None
            or verdict.unsure
            or verdict.is_correct is None
        ):
            llm_correct = None
            any_unsure = True
        else:
            llm_correct = verdict.is_correct
        model_correct = getattr(item, "model_is_correct", None)
        if (
            hidden_figure
            and checked is None
            and llm_correct is not None
            and model_correct is not None
            and model_correct != llm_correct
        ):
            any_conflict = True
        statements.append(
            TrueFalseStatement(
                id=item.id,
                content=item.content,
                is_correct=llm_correct,
                model_is_correct=model_correct,
            )
        )

    if any_unsure:
        reasons.append(LLM_VERIFIER_UNSURE)
    if any_conflict:
        reasons.append(LLM_VERIFIER_CONFLICT)
    deduped = list(dict.fromkeys(reasons))
    status = (
        VerificationStatus.PASSED if not deduped else VerificationStatus.NEEDS_REVIEW
    )
    return GeneratedTrueFalse(
        sequence=blueprint.sequence,
        stem=draft.stem,
        statements=statements,
        solution=_model_solution(draft),
        difficulty=blueprint.difficulty,
        score=blueprint.score,
        verification_status=status,
        reject_reasons=deduped,
        retrieved_chunk_ids=list(chunk_ids),
    )


async def verify_true_false_cascade(
    llm: StructuredLLM | None,
    blueprint: QuestionBlueprint,
    draft: TrueFalseDraft | TrueFalseDraftWithSolution,
    chunk_ids: list[str],
    *,
    use_llm: bool,
    use_sympy: bool = False,
) -> GeneratedTrueFalse:
    """Default: LLM only. Rule/Viète path only when ``use_sympy``."""
    if use_sympy:
        question = verify_true_false(blueprint, draft, chunk_ids)
        if (
            not use_llm
            or llm is None
            or question.verification_status == VerificationStatus.PASSED
            or not _needs_llm_fallback(question.reject_reasons)
        ):
            return question
        return await _llm_true_false(llm, blueprint, draft, chunk_ids)

    if use_llm and llm is not None:
        return await _llm_true_false(llm, blueprint, draft, chunk_ids)
    return accept_true_false_unchecked(blueprint, draft, chunk_ids)


async def verify_essay_cascade(
    llm: StructuredLLM | None,
    blueprint: QuestionBlueprint,
    stem: str,
    rubric: GeneratedRubricResult,
    chunk_ids: list[str],
    *,
    use_llm: bool,
    use_sympy: bool = False,
) -> GeneratedEssay:
    """Default: LLM review-and-fix of final_answer. Checkpoint when ``use_sympy``."""
    if use_sympy:
        question = verify_essay(blueprint, stem, rubric, chunk_ids)
    else:
        question = accept_essay_unchecked(blueprint, stem, rubric, chunk_ids)

    if not use_llm or llm is None:
        return question
    if use_sympy and question.verification_status != VerificationStatus.PASSED:
        return question

    fixed = await review_and_fix_essay(llm, stem, rubric.final_answer)
    if fixed.stem_invalid:
        return question.model_copy(
            update={
                "verification_status": VerificationStatus.NEEDS_REVIEW,
                "reject_reasons": list(
                    dict.fromkeys([*question.reject_reasons, ESSAY_STEM_INVALID])
                ),
            }
        )

    answer = (fixed.final_answer or "").strip()
    if not answer:
        return question.model_copy(
            update={
                "verification_status": VerificationStatus.NEEDS_REVIEW,
                "reject_reasons": list(
                    dict.fromkeys([*question.reject_reasons, LLM_REVIEW_FIX_FAILED])
                ),
            }
        )
    if not fixed.is_correct:
        return question.model_copy(
            update={
                "final_answer": answer,
                "verification_status": VerificationStatus.NEEDS_REVIEW,
            }
        )
    accepted = question.model_copy(
        update={
            "final_answer": answer,
            "verification_status": VerificationStatus.PASSED,
            "reject_reasons": [],
        }
    )
    if not approx_values_mismatch(answer):
        return accepted
    return accepted.model_copy(
        update={
            "verification_status": VerificationStatus.NEEDS_REVIEW,
            "reject_reasons": [ESSAY_NUMERIC_MISMATCH],
        }
    )
