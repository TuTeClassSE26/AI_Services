"""One-shot review: accept a draft or return a corrected version."""

from __future__ import annotations

from typing import ClassVar, Protocol

from pydantic import BaseModel, Field

from app.schemas.assignment_generation import McqChoice, McqDraft, McqDraftWithSolution
from app.schemas.common import APIModel
from app.services.assignment_generation.figure_first import (
    FIGURE_DATA_MARKER,
    split_figure_data,
)

LLM_REVIEW_FIX_FAILED = "llm_review_fix_failed"
ESSAY_STEM_INVALID = "essay_stem_invalid"
MULTIPLE_VALID_CHOICES = "multiple_valid_choices"
MISSING_CORRECT_CHOICE = "missing_correct_choice"


def _model_answer(draft: McqDraft) -> str:
    answer = getattr(draft, "model_answer", "") or ""
    return answer.strip().upper()


def _model_solution(draft: object) -> str:
    solution = getattr(draft, "solution", "") or ""
    return solution.strip()


_MCQ_SYSTEM = """\
You review one Vietnamese high-school multiple-choice math item.
Solve the stem with a concrete calculation.

List EVERY choice label that is mathematically valid for the stem in
valid_choice_labels (not only the intended key). Meta-answers like
"not enough information" count only when no concrete choice fully satisfies
a well-posed unique-answer stem; if two equations both satisfy "goes through M",
list both labels.

If the item is already correct (exactly one valid choice among A–D, and
model_answer matches that choice), set is_correct=true.
Leave stem, choices, solution, model_answer, and notes empty.
Do not repeat the stem, the choices, or the solution.
If anything is wrong (0 or ≥2 valid choices, wrong key, bad stem, bad math,
missing correct option), set is_correct=false and return a corrected item:
- Keep the same problem type / method; only change numbers or choices as needed.
- After correction, exactly one of A–D must be valid; valid_choice_labels must
  contain only that one label; model_answer must match it.
- Never pick a "nearest" wrong option; change the choices so the true answer appears.
- solution must briefly justify the correct choice.
If hidden figure data is provided, use it only to check the math. Never copy its
formulas, coefficients, or coordinates into stem, choices, or solution.
When is_correct is false, keep notes under 120 characters.
"""

_ESSAY_SYSTEM = """\
You review one Vietnamese high-school essay math item and its final_answer.
Solve the stem yourself.

First check every statement the stem asks the student to prove, show or deduce
("chứng minh", "chứng tỏ", "suy ra"), one entry per statement in claims: each
equality, similarity, parallel, perpendicular, concyclic or collinear statement
is its own entry. Never assume a statement is true because the stem says so or
because final_answer repeats it. Test it on a concrete case: place coordinates
(or pick numbers) that satisfy only the givens, compute both sides or the angles
or slopes in check, then set holds. With free givens, test one generic case, not
a symmetric or special one. If any statement is false, the stem is wrong: set
stem_invalid=true. A stem that asks for no proof has an empty claims list.

If the stem asks the student to find/identify an object (intersection point,
solution, maximum, minimum, a named point A, etc.) but that object does NOT
exist given the stem data, set stem_invalid=true. Do NOT only rewrite
final_answer to say "no intersection" / "does not exist" while leaving a
broken stem that still asks to find that object.

If the stem is solvable and the supplied working is correct, set is_correct=true
and stem_invalid=false.
If the stem is solvable but the supplied working is wrong, set is_correct=false
and stem_invalid=false, and correct the result.
final_answer is the short key shown to the teacher, not the working.
Return only the final result of each quantity the stem asks for, one line each,
in LaTeX. Do not include derivations, the word "vì", or intermediate steps.
Drop that working even when the supplied final_answer is already correct.
Keep notes under 120 characters.

Open-ended items (give an example, find ONE value or object that satisfies a
condition, several valid answers, draw or represent, explain, comment) have no
single answer. Their final_answer starts with "Đáp án mở:" and states the
acceptance criteria plus one valid example. Mark it correct when the criteria
are right and the example satisfies them, even if you would pick another
example; never force it into one unique value.
"""

_ESSAY_SOLVE_SYSTEM = """\
Solve one Vietnamese high-school essay math item.
Return only final_answer, in Vietnamese: the final result of each quantity the stem
asks for, one line each, math in LaTeX between $ signs. No derivation.
For a part that asks for a proof, state the proven conclusion in one line.
For an open-ended item (give an example, explain, draw...), start with "Đáp án mở:"
and state the acceptance criteria plus one valid example.
If hidden figure data is provided, use it only to compute; never copy its formulas,
coordinates or given lengths into final_answer.
"""


class StructuredLLM(Protocol):
    """Protocol for model calls returning structured responses."""

    async def create_structured_completion(
        self,
        messages: list[dict[str, object]],
        response_model: type[BaseModel],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> BaseModel:
        """Request a completion parsed into the specified response model."""
        ...


class McqReviewFixResult(APIModel):
    """Accepted or corrected MCQ draft.

    A correct item leaves the question fields empty. Those fields are filled
    only when the item must be replaced.
    """

    reasoning_effort: ClassVar[str] = "medium"

    is_correct: bool = False
    stem: str = Field(
        default="",
        description="Empty when is_correct is true. Corrected stem otherwise.",
    )
    choices: list[McqChoice] = Field(
        default_factory=list,
        description="Empty when is_correct is true. Corrected choices otherwise.",
    )
    solution: str = Field(
        default="",
        description="Empty when is_correct is true. Corrected solution otherwise.",
    )
    model_answer: str = Field(
        default="",
        max_length=4,
        description="Empty when is_correct is true. Corrected label otherwise.",
    )
    valid_choice_labels: list[str] = Field(
        default_factory=list,
        description="Every mathematically valid choice label. Labels only, no choice text.",
    )
    notes: str = Field(
        default="",
        description="Empty when is_correct is true. Otherwise at most 120 characters.",
    )


class EssayClaimCheck(APIModel):
    """One statement the stem asks to prove, tested with numbers."""

    claim: str = ""
    check: str = Field(
        default="",
        description="Coordinates or numbers chosen from the givens and the computed values.",
    )
    holds: bool = True


class EssayReviewFixResult(APIModel):
    """Accepted or corrected essay final answer; may flag an invalid stem."""

    reasoning_effort: ClassVar[str] = "medium"

    # First, so the model tests the statements before it judges the item.
    claims: list[EssayClaimCheck] = Field(default_factory=list)
    is_correct: bool = False
    stem_invalid: bool = False
    final_answer: str = Field(
        default="",
        description=(
            "Short final results only, one line per asked quantity, in LaTeX. "
            "No derivation or intermediate steps."
        ),
    )
    notes: str = ""


class EssaySolveResult(APIModel):
    """Final answer of an essay generated without a grading rubric."""

    reasoning_effort: ClassVar[str] = "medium"

    final_answer: str = Field(
        default="",
        description="Short final results only, one line per asked quantity.",
    )


def _student_stem_and_hidden(stem: str) -> tuple[str, str]:
    student = split_figure_data(stem)
    hidden = ""
    if FIGURE_DATA_MARKER in stem:
        hidden = stem.split(FIGURE_DATA_MARKER, 1)[1].strip()
    return student, hidden


def _normalize_labels(labels: list[str], allowed: set[str]) -> list[str]:
    seen: list[str] = []
    for raw in labels:
        label = (raw or "").strip().upper()
        if label in allowed and label not in seen:
            seen.append(label)
    return seen


async def review_and_fix_mcq(
    llm: StructuredLLM,
    draft: McqDraft,
) -> tuple[McqDraftWithSolution | None, list[str]]:
    """Return (fixed draft, reject reasons). Draft is None when unusable."""
    choice_lines = "\n".join(
        f"{choice.label.strip().upper()}. {choice.content}" for choice in draft.choices
    )
    model_answer = _model_answer(draft) or "(missing)"
    solution = _model_solution(draft) or "(missing)"
    student_stem, hidden_figure = _student_stem_and_hidden(draft.stem)
    hidden_block = ""
    if hidden_figure:
        hidden_block = (
            "\nHidden figure data (checking only; the student sees a drawing, not this text). "
            "Do not copy formulas, coefficients, coordinates, lengths, or intervals from this "
            "block into stem, choices, or solution. Write the solution by reading the graph, "
            "for example 'Từ đồ thị, parabol mở lên và có đỉnh tại x = 3'.\n"
            f"{hidden_figure}\n\n"
        )
    user = (
        "Review this MCQ. If it is already correct, return is_correct=true and "
        "valid_choice_labels only. Leave stem, choices, solution, model_answer, "
        "and notes empty. If it is wrong, return the corrected full item. "
        "Always fill valid_choice_labels with every mathematically valid choice.\n\n"
        f"Stem:\n{student_stem}\n\n"
        f"{hidden_block}"
        f"Choices:\n{choice_lines}\n\n"
        f"Claimed model_answer: {model_answer}\n"
        f"Claimed solution:\n{split_figure_data(solution)}"
    )
    result = await llm.create_structured_completion(
        [{"role": "system", "content": _MCQ_SYSTEM}, {"role": "user", "content": user}],
        McqReviewFixResult,
        temperature=0.0,
    )
    assert isinstance(result, McqReviewFixResult)
    draft_choices = [
        McqChoice(label=choice.label.strip().upper(), content=choice.content.strip())
        for choice in draft.choices
        if choice.content.strip()
    ]
    claimed = _model_answer(draft)
    if result.is_correct:
        allowed = {choice.label for choice in draft_choices}
        valid = _normalize_labels(result.valid_choice_labels, allowed)
        echoed = (result.model_answer or "").strip().upper()
        reasons: list[str] = []
        if len(valid) > 1:
            reasons.append(MULTIPLE_VALID_CHOICES)
            label = claimed if claimed in allowed else valid[0]
        elif len(valid) == 1:
            label = valid[0]
        elif echoed in allowed:
            label = echoed
        else:
            label = claimed
        if label not in allowed or len(draft_choices) < 2:
            return None, [LLM_REVIEW_FIX_FAILED]
        fixed = McqDraftWithSolution(
            stem=student_stem,
            choices=draft_choices,
            solution=split_figure_data(solution) or "Correct.",
            model_answer=label,
        )
        return fixed, reasons

    label = (result.model_answer or "").strip().upper()
    choices = [
        McqChoice(label=choice.label.strip().upper(), content=choice.content.strip())
        for choice in result.choices
        if choice.content.strip()
    ]
    allowed = {choice.label for choice in choices}
    if label not in allowed or len(choices) < 2:
        return None, [LLM_REVIEW_FIX_FAILED]

    valid = _normalize_labels(result.valid_choice_labels, allowed)
    reasons = []
    if len(valid) > 1:
        reasons.append(MULTIPLE_VALID_CHOICES)
    elif len(valid) == 0 or label not in valid:
        reasons.append(MISSING_CORRECT_CHOICE)
    fixed = McqDraftWithSolution(
        stem=split_figure_data(result.stem.strip() or draft.stem),
        choices=choices,
        solution=split_figure_data((result.solution or solution or "Correct.").strip()),
        model_answer=label,
    )
    return fixed, reasons


async def solve_essay(llm: StructuredLLM, stem: str) -> str:
    """Short final answer of an essay, for items generated without a rubric.

    Args:
        llm: Structured model client.
        stem: Essay stem, with the hidden figure data when the item has a figure.

    Returns:
        The final answer, or "" when the model gave none.
    """
    result = await llm.create_structured_completion(
        [
            {"role": "system", "content": _ESSAY_SOLVE_SYSTEM},
            {"role": "user", "content": f"Stem:\n{stem}"},
        ],
        EssaySolveResult,
        temperature=0.0,
    )
    assert isinstance(result, EssaySolveResult)
    return result.final_answer.strip()


async def review_and_fix_essay(
    llm: StructuredLLM,
    stem: str,
    final_answer: str,
) -> EssayReviewFixResult:
    """Accept, correct final_answer, or flag an invalid stem."""
    user = (
        "Review this essay item. First test every statement the stem asks to prove. "
        "If one is false, or the stem asks for a non-existent object, set "
        "stem_invalid=true. Otherwise return is_correct and a corrected final_answer "
        "that contains only the final results, not the working.\n\n"
        f"Stem:\n{stem}\n\nFinal answer:\n{final_answer or '(empty)'}"
    )
    result = await llm.create_structured_completion(
        [
            {"role": "system", "content": _ESSAY_SYSTEM},
            {"role": "user", "content": user},
        ],
        EssayReviewFixResult,
        temperature=0.0,
    )
    assert isinstance(result, EssayReviewFixResult)
    if result.stem_invalid or any(not claim.holds for claim in result.claims):
        return result.model_copy(
            update={
                "is_correct": False,
                "stem_invalid": True,
                "final_answer": (final_answer or "").strip(),
            }
        )
    answer = (result.final_answer or "").strip() or (final_answer or "").strip()
    return result.model_copy(update={"final_answer": answer or "(empty)"})
