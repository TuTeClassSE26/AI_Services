"""One-shot review: accept a draft or return a corrected version."""

from __future__ import annotations

from typing import Protocol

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


_REFERENCE_MAX_CHARS = 3000

_MCQ_SYSTEM = """\
You review one Vietnamese high-school multiple-choice math item.
Solve the stem with a concrete calculation.

Curriculum / reference knowledge (when provided) is AUTHORITATIVE for notation
and conventions (for example y^2=2px has focus (p/2,0) and directrix x=-p/2).
Do not replace a supplied curriculum convention with another textbook form
(such as y^2=4ax with focus (a,0)) when the reference uses the Vietnamese form.

List EVERY choice label that is mathematically valid for the stem in
valid_choice_labels (not only the intended key). Meta-answers like
"not enough information" count only when no concrete choice fully satisfies
a well-posed unique-answer stem; if two equations both satisfy "goes through M",
list both labels.

If the item is already correct (exactly one valid choice among A–D, and
model_answer matches that choice), set is_correct=true and return the same item.
If anything is wrong (0 or ≥2 valid choices, wrong key, bad stem, bad math,
missing correct option), set is_correct=false and return a corrected item:
- Keep the same problem type / method; only change numbers or choices as needed.
- After correction, exactly one of A–D must be valid; valid_choice_labels must
  contain only that one label; model_answer must match it.
- Never pick a "nearest" wrong option; change the choices so the true answer appears.
- solution must briefly justify the correct choice.
If hidden figure data is provided, use it only to check the math. Never copy its
formulas, coefficients, or coordinates into stem, choices, or solution.
Keep notes under 120 characters.
"""

_ESSAY_SYSTEM = """\
You review one Vietnamese high-school essay math item and its final_answer.
Solve the stem yourself.

Curriculum / reference knowledge (when provided) is AUTHORITATIVE for notation
and conventions. Do not swap curriculum conventions for another textbook form.

If the stem asks the student to find/identify an object (intersection point,
solution, maximum, minimum, a named point A, etc.) but that object does NOT
exist given the stem data, set stem_invalid=true. Do NOT only rewrite
final_answer to say "no intersection" / "does not exist" while leaving a
broken stem that still asks to find that object.

If the stem is solvable and final_answer is correct, set is_correct=true and
stem_invalid=false, and return the same final_answer.
If the stem is solvable but final_answer is wrong, set is_correct=false,
stem_invalid=false, and return a corrected final_answer for THIS stem.
Keep notes under 120 characters.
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
    """Accepted or corrected MCQ draft."""

    is_correct: bool = False
    stem: str = Field(min_length=1)
    choices: list[McqChoice] = Field(min_length=2)
    solution: str = ""
    model_answer: str = Field(min_length=1, max_length=4)
    valid_choice_labels: list[str] = Field(default_factory=list)
    notes: str = ""


class EssayReviewFixResult(APIModel):
    """Accepted or corrected essay final answer; may flag an invalid stem."""

    is_correct: bool = False
    stem_invalid: bool = False
    final_answer: str = ""
    notes: str = ""


def _student_stem_and_hidden(stem: str) -> tuple[str, str]:
    student = split_figure_data(stem)
    hidden = ""
    if FIGURE_DATA_MARKER in stem:
        hidden = stem.split(FIGURE_DATA_MARKER, 1)[1].strip()
    return student, hidden


def _clip_reference(reference_text: str) -> str:
    text = (reference_text or "").strip()
    if len(text) <= _REFERENCE_MAX_CHARS:
        return text
    return text[: _REFERENCE_MAX_CHARS - 20] + "\n…[truncated]…"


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
    *,
    reference_text: str = "",
) -> tuple[McqDraftWithSolution | None, list[str]]:
    """Return (fixed draft, reject reasons). Draft is None when unusable."""
    choice_lines = "\n".join(
        f"{choice.label.strip().upper()}. {choice.content}" for choice in draft.choices
    )
    model_answer = _model_answer(draft) or "(missing)"
    solution = _model_solution(draft) or "(missing)"
    reference = _clip_reference(reference_text)
    reference_block = (
        f"\n\nCurriculum / reference knowledge (authoritative):\n{reference}\n"
        if reference
        else ""
    )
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
        "Review this MCQ. Return is_correct=true if already fine, otherwise return "
        "the corrected full item (stem, four choices, solution, model_answer). "
        "Always fill valid_choice_labels with every mathematically valid choice.\n\n"
        f"Stem:\n{student_stem}\n\n"
        f"{hidden_block}"
        f"Choices:\n{choice_lines}\n\n"
        f"Claimed model_answer: {model_answer}\n"
        f"Claimed solution:\n{split_figure_data(solution)}"
        f"{reference_block}"
    )
    result = await llm.create_structured_completion(
        [{"role": "system", "content": _MCQ_SYSTEM}, {"role": "user", "content": user}],
        McqReviewFixResult,
        temperature=0.0,
    )
    assert isinstance(result, McqReviewFixResult)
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
    reasons: list[str] = []
    if len(valid) > 1:
        reasons.append(MULTIPLE_VALID_CHOICES)
    elif len(valid) == 0 or label not in valid:
        reasons.append(MISSING_CORRECT_CHOICE)

    if result.is_correct:
        draft_choices = [
            McqChoice(label=choice.label.strip().upper(), content=choice.content.strip())
            for choice in draft.choices
            if choice.content.strip()
        ]
        fixed = McqDraftWithSolution(
            stem=student_stem,
            choices=draft_choices or choices,
            solution=split_figure_data(solution) or (result.solution or "Correct.").strip(),
            model_answer=label,
        )
    else:
        fixed = McqDraftWithSolution(
            stem=split_figure_data(result.stem.strip() or draft.stem),
            choices=choices,
            solution=split_figure_data(
                (result.solution or solution or "Correct.").strip()
            ),
            model_answer=label,
        )
    if reasons:
        return fixed, reasons
    return fixed, []


async def review_and_fix_essay(
    llm: StructuredLLM,
    stem: str,
    final_answer: str,
    *,
    reference_text: str = "",
) -> EssayReviewFixResult:
    """Accept, correct final_answer, or flag an invalid stem."""
    reference = _clip_reference(reference_text)
    reference_block = (
        f"\n\nCurriculum / reference knowledge (authoritative):\n{reference}\n"
        if reference
        else ""
    )
    user = (
        "Review this essay item. If the stem asks for a non-existent object, set "
        "stem_invalid=true. Otherwise return is_correct / corrected final_answer.\n\n"
        f"Stem:\n{stem}\n\nFinal answer:\n{final_answer or '(empty)'}"
        f"{reference_block}"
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
    if result.stem_invalid:
        return result.model_copy(
            update={
                "is_correct": False,
                "final_answer": (final_answer or "").strip(),
            }
        )
    answer = (result.final_answer or "").strip() or (final_answer or "").strip()
    return result.model_copy(update={"final_answer": answer or "(empty)"})
