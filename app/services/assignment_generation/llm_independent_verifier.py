"""LLM independent solver for questions SymPy/rule checkers cannot grade."""

from __future__ import annotations

from typing import ClassVar, Protocol

from pydantic import BaseModel, Field

from app.schemas.assignment_generation import McqChoice, TrueFalseStatementDraft
from app.schemas.common import APIModel

LLM_VERIFIER_CONFLICT = "llm_verifier_conflict"
LLM_VERIFIER_UNSURE = "llm_verifier_unsure"

_SYSTEM = """\
You are an independent exam verifier. Solve or judge the question yourself.
Do not invent missing data. If the stem is incomplete or ambiguous, set unsure=true.
Before choosing an answer, perform at least one concrete calculation or substitution
using the numbers/conditions in the stem (for example substitute a point into a line,
compare distance-squared with R^2, compute 2p from a parabola equation, or multiply slopes).
Do not rely on vague notes such as "same coefficients" without computing the free term.
Do not explain at length; keep notes under 120 characters but include the key numeric step.
Never reuse or assume a teacher/model answer — you are not given one.
If exactly one choice matches your calculation, set answer_label to that label (A/B/C/D)
and unsure=false. Never leave answer_label null when a matching choice exists.
If no choice matches, set answer_label=null and unsure=true. Never conclude the correct
option in notes while leaving answer_label null with unsure=false.
Never pick a label that contradicts the numeric step in your notes.
"""

_TRUE_FALSE_SYSTEM = """\
You judge Vietnamese high-school true/false statements.
For each statement id, set is_correct to whether THAT statement is true.
Do the arithmetic first. is_correct must match that arithmetic:
if your calculation shows the stated equality or inequality holds, set is_correct=true;
if it does not hold, set is_correct=false.
Do not set is_correct=false when your own numeric step shows the statement is true.
If a statement cannot be judged from the given text, set unsure=true on that statement.
Keep notes under 120 characters and include the key numeric step.
Never reuse or assume a teacher/model answer — you are not given one.
"""

_ESSAY_SYSTEM = """\
You are an independent exam verifier for essay items.
Do not invent missing data. If the stem is incomplete or ambiguous, set unsure=true.
Check whether final_answer is consistent with solving THIS stem (not a sample problem).
Use the standard formulas implied by the stem; do not reject a correct standard-form result.
Keep notes under 120 characters and mention the key comparison briefly.
Never reuse or assume a teacher/model answer beyond the final_answer field provided.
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


class McqIndependentSolveResult(APIModel):
    """Independent MCQ key. ``answer_label`` is null when unsure."""

    reasoning_effort: ClassVar[str] = "medium"

    answer_label: str | None = None
    unsure: bool = False
    notes: str = ""


class TrueFalseStatementVerdict(APIModel):
    """Represent true false statement verdict data."""

    id: str = Field(min_length=1)
    is_correct: bool | None = None
    unsure: bool = False


class TrueFalseIndependentSolveResult(APIModel):
    """Represent true false independent solve result data."""

    reasoning_effort: ClassVar[str] = "medium"

    statements: list[TrueFalseStatementVerdict] = Field(default_factory=list)
    unsure: bool = False
    notes: str = ""


class EssayIndependentCheckResult(APIModel):
    """Light consistency check — not a full rewrite of the solution."""

    reasoning_effort: ClassVar[str] = "medium"

    solvable: bool = True
    answer_consistent: bool = True
    unsure: bool = False
    notes: str = ""


async def solve_mcq_independently(
    llm: StructuredLLM,
    stem: str,
    choices: list[McqChoice],
) -> McqIndependentSolveResult:
    """Solve an MCQ from stem + choices only (no model_answer)."""
    choice_lines = "\n".join(
        f"{choice.label.strip().upper()}. {choice.content}" for choice in choices
    )
    user = (
        "Solve this multiple-choice question. First compute the needed value from the "
        "stem, then return exactly one answer_label (A/B/C/…) matching a choice, "
        "or set answer_label=null and unsure=true when none match.\n\n"
        f"Stem:\n{stem}\n\nChoices:\n{choice_lines}"
    )
    result = await llm.create_structured_completion(
        [{"role": "system", "content": _SYSTEM}, {"role": "user", "content": user}],
        McqIndependentSolveResult,
        temperature=0.0,
    )
    assert isinstance(result, McqIndependentSolveResult)
    if result.answer_label:
        result = result.model_copy(
            update={"answer_label": result.answer_label.strip().upper()}
        )
    # Normalize inconsistent model output: concluded without a label.
    if not result.unsure and not result.answer_label:
        result = result.model_copy(update={"unsure": True})
    return result


async def solve_true_false_independently(
    llm: StructuredLLM,
    stem: str,
    statements: list[TrueFalseStatementDraft],
) -> TrueFalseIndependentSolveResult:
    """Judge each statement without seeing model verdicts."""
    lines = "\n".join(f"- [{item.id}] {item.content}" for item in statements)
    user = (
        "Judge every statement, including a statement that depends on the stem "
        "or on a quantity introduced by an earlier statement. "
        "Return one verdict for each id. Do not skip a dependent statement. "
        "For each id return is_correct true/false, or unsure on that statement. "
        "Use a concrete check against the stem when possible.\n\n"
        f"Stem:\n{stem}\n\nStatements:\n{lines}"
    )
    result = await llm.create_structured_completion(
        [
            {"role": "system", "content": _TRUE_FALSE_SYSTEM},
            {"role": "user", "content": user},
        ],
        TrueFalseIndependentSolveResult,
        temperature=0.0,
    )
    assert isinstance(result, TrueFalseIndependentSolveResult)
    return result


async def check_essay_independently(
    llm: StructuredLLM,
    stem: str,
    final_answer: str,
) -> EssayIndependentCheckResult:
    """Check solvability and whether final_answer could match the stem."""
    user = (
        "Check this essay item. solvable=false if the stem cannot be answered. "
        "answer_consistent=false only if final_answer clearly conflicts with a correct "
        "solution of THIS stem. If final_answer matches the standard method for the stem, "
        "set answer_consistent=true.\n\n"
        f"Stem:\n{stem}\n\nFinal answer:\n{final_answer or '(empty)'}"
    )
    result = await llm.create_structured_completion(
        [
            {"role": "system", "content": _ESSAY_SYSTEM},
            {"role": "user", "content": user},
        ],
        EssayIndependentCheckResult,
        temperature=0.0,
    )
    assert isinstance(result, EssayIndependentCheckResult)
    return result
