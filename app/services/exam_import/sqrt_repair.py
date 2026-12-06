"""Put the radicand back inside an empty ``\\sqrt{ }``.

OCR (Mathpix) reads a plain "√(x − 3)" or "√12" from the file as an empty root followed by
its argument: ``\\sqrt{ }(\\mathrm{x}-3)`` and ``\\sqrt{ } 12``. Rendered, that is a root
over nothing next to "(x−3)". The argument right after the empty root is moved inside it:

- a bracketed group ``(...)``, ``\\left(...\\right)`` or ``{...}`` without its brackets;
- otherwise one atom: a number, a letter, or a command such as ``\\mathrm{x}``.

An empty root with nothing usable after it is left as it is.
"""

from __future__ import annotations

import re

from app.schemas.exam_imports import (
    QuestionChoice,
    QuestionStatement,
    StructuredQuestion,
)

_EMPTY_ROOT = re.compile(r"\\sqrt\s*\{\s*\}")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_LETTER = re.compile(r"[A-Za-z]")
_COMMAND_WITH_ARG = re.compile(r"\\[A-Za-z]+\s*\{")
_PAIRS = {"(": ")", "[": "]", "{": "}"}


def _closing(text: str, start: int) -> int | None:
    """Index of the bracket closing the one at ``start``, or None when unbalanced."""
    opening = text[start]
    closing = _PAIRS[opening]
    depth = 0
    for index in range(start, len(text)):
        char = text[index]
        if char == "\\":
            continue
        if char == opening and (index == 0 or text[index - 1] != "\\"):
            depth += 1
        elif char == closing and (index == 0 or text[index - 1] != "\\"):
            depth -= 1
            if depth == 0:
                return index
    return None


def _take_argument(text: str, start: int) -> tuple[str, int] | None:
    """The radicand starting at ``start`` and the index just after it."""
    index = start
    while index < len(text) and text[index] == " ":
        index += 1
    if index >= len(text):
        return None

    if text.startswith(r"\left(", index):
        depth, cursor = 0, index
        while cursor < len(text):
            if text.startswith(r"\left", cursor):
                depth += 1
                cursor += len(r"\left")
            elif text.startswith(r"\right", cursor):
                depth -= 1
                if depth == 0:
                    inner = text[index + len(r"\left(") : cursor]
                    end = cursor + len(r"\right") + 1
                    return inner.strip(), end
                cursor += len(r"\right")
            else:
                cursor += 1
        return None

    if text[index] in _PAIRS:
        end = _closing(text, index)
        if end is None:
            return None
        return text[index + 1 : end].strip(), end + 1

    command = _COMMAND_WITH_ARG.match(text, index)
    if command:
        end = _closing(text, command.end() - 1)
        if end is None:
            return None
        # \frac{1}{2}, \dfrac{x}{3}, \binom{n}{k}: take every argument group, not just the first.
        while end + 1 < len(text) and text[end + 1] == "{":
            next_end = _closing(text, end + 1)
            if next_end is None:
                return None
            end = next_end
        return text[index : end + 1], end + 1

    for pattern in (_NUMBER, _LETTER):
        atom = pattern.match(text, index)
        if atom:
            return atom.group(0), atom.end()
    return None


def repair_empty_roots(text: str | None) -> str | None:
    """Rewrite each ``\\sqrt{ }`` followed by its argument as ``\\sqrt{argument}``."""
    if not text or not _EMPTY_ROOT.search(text):
        return text
    parts: list[str] = []
    cursor = 0
    for match in _EMPTY_ROOT.finditer(text):
        if match.start() < cursor:
            continue
        taken = _take_argument(text, match.end())
        if taken is None or not taken[0]:
            continue
        radicand, end = taken
        parts.append(text[cursor : match.start()])
        parts.append(rf"\sqrt{{{repair_empty_roots(radicand)}}}")
        cursor = end
    parts.append(text[cursor:])
    return "".join(parts)


def repair_question_roots(
    questions: list[StructuredQuestion],
) -> list[StructuredQuestion]:
    """Apply :func:`repair_empty_roots` to stems, choices, statements and answers in place."""
    for question in questions:
        question.stem = repair_empty_roots(question.stem) or question.stem
        question.choices = [_repaired_choice(choice) for choice in question.choices]
        question.statements = [
            _repaired_statement(statement) for statement in question.statements
        ]
        if question.answer:
            question.answer = repair_empty_roots(question.answer)
        question.answers = [repair_empty_roots(a) or a for a in question.answers]
    return questions


def _repaired_choice(choice: QuestionChoice) -> QuestionChoice:
    fixed = repair_empty_roots(choice.content)
    if fixed == choice.content:
        return choice
    return choice.model_copy(update={"content": fixed})


def _repaired_statement(statement: QuestionStatement) -> QuestionStatement:
    fixed = repair_empty_roots(statement.content)
    if fixed == statement.content:
        return statement
    return statement.model_copy(update={"content": fixed})
