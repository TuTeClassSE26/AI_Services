"""Light deterministic LaTeX cleanup after GPT structure resolve."""

from __future__ import annotations

import re
from collections import Counter

from app.schemas.exam_imports import DocumentBlock, QuestionChoice, StructuredQuestion

_WRAPPED_SINGLE_LETTER = re.compile(
    r"\$\\(?:mathbf|mathrm|mathit|boldsymbol)?\{?([a-z])\}?\$|\$([a-z])\$",
)
_BARE_EXPONENT = re.compile(r"(\d)\^([a-zA-Z])\+([a-zA-Z0-9]+)")
_LEADING_EQ = re.compile(
    r"^([A-Za-z]|[A-Za-z]_\{[^}]+\}|[A-Za-z]_\d+)\s*=\s*"
)
_CHOICE_MATH = re.compile(
    r"^([A-D])\.\s*\$(.+)\$\s*\.?$",
    re.DOTALL,
)


def apply_latex_postprocess(
    questions: list[StructuredQuestion],
    blocks: list[DocumentBlock],
) -> list[StructuredQuestion]:
    """Unwrap not_formula letters and fix a few clear exponent / MCQ patterns."""
    plain_letters = {
        (block.metadata or {}).get("chosen_latex", "").strip().lower()
        for block in blocks
        if (block.metadata or {}).get("formula_decision") == "not_formula"
    }
    plain_letters = {letter for letter in plain_letters if letter and len(letter) == 1}

    result: list[StructuredQuestion] = []
    for question in questions:
        stem = _fix_text(question.stem, plain_letters)
        choices = [
            choice.model_copy(update={"content": _fix_text(choice.content, plain_letters)})
            for choice in question.choices
        ]
        choices = _normalize_mcq_choice_equals(choices)
        result.append(question.model_copy(update={"stem": stem, "choices": choices}))
    return result


def _fix_text(text: str, plain_letters: set[str]) -> str:
    if not text:
        return text
    fixed = text

    def _unwrap(match: re.Match[str]) -> str:
        letter = (match.group(1) or match.group(2) or "").lower()
        if letter in plain_letters:
            return letter
        return match.group(0)

    if plain_letters:
        fixed = _WRAPPED_SINGLE_LETTER.sub(_unwrap, fixed)

    # 2^x+3 → 2^{x+3} when not already braced
    fixed = _BARE_EXPONENT.sub(r"\1^{\2+\3}", fixed)
    return fixed


def _normalize_mcq_choice_equals(
    choices: list[QuestionChoice],
) -> list[QuestionChoice]:
    """If most choices use '$X=...$', add the same leading 'X=' to RHS-only ones."""
    if len(choices) < 2:
        return choices

    parsed: list[tuple[str, str, str | None, str]] = []
    for choice in choices:
        text = (choice.content or "").strip()
        label = (choice.label or "").strip().upper() or (text[:1] if text else "?")
        match = _CHOICE_MATH.match(text)
        if not match:
            math_only = re.match(r"^\$(.+)\$$", text, re.DOTALL)
            if math_only:
                math = math_only.group(1).strip().rstrip(".")
                lead = _LEADING_EQ.match(math)
                if lead:
                    parsed.append((label, text, lead.group(1), math[lead.end() :]))
                else:
                    parsed.append((label, text, None, math))
            else:
                parsed.append((label, text, None, ""))
            continue
        math = match.group(2).strip().rstrip(".")
        lead = _LEADING_EQ.match(math)
        if lead:
            parsed.append((label, text, lead.group(1), math[lead.end() :]))
        else:
            parsed.append((label, text, None, math))

    symbols = [item[2] for item in parsed if item[2]]
    if len(symbols) < 2:
        return choices
    sym, count = Counter(symbols).most_common(1)[0]
    if count < 2:
        return choices

    out: list[QuestionChoice] = []
    for choice, (label, _full, lead, rhs) in zip(choices, parsed, strict=True):
        if lead is not None or not rhs:
            out.append(choice)
            continue
        content = f"{label}. ${sym}={rhs}$"
        out.append(choice.model_copy(update={"content": content}))
    return out
