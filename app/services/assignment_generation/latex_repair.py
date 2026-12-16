"""Repair generated LaTeX so the exam text can be rendered."""

from __future__ import annotations

import re

from app.schemas.assignment_generation import (
    GeneratedEssay,
    GeneratedMcq,
    GeneratedTrueFalse,
)
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
from app.services.essay_grading.rubric_generator import sanitize_latex_text

GeneratedItem = GeneratedMcq | GeneratedTrueFalse | GeneratedEssay

_MATH_REGION = re.compile(
    r"\$\$[\s\S]*?\$\$"
    r"|\\\[[\s\S]*?\\\]"
    r"|\\\([\s\S]*?\\\)"
    r"|\$[^$\n]*\$"
    r"|\\begin\{(?:equation\*?|align\*?|aligned|gather\*?|gathered|cases)\}"
    r"[\s\S]*?"
    r"\\end\{(?:equation\*?|align\*?|aligned|gather\*?|gathered|cases)\}"
)
_SPACED_COMMAND = re.compile(r"\\[ \t]+([A-Za-z]+)")
# "\ " is a LaTeX space. Outside $...$ it shows as a literal backslash ("a)\ 6√5").
_TEXT_LATEX_SPACE = re.compile(r"(?<!\\)\\ ")
_FORMULA_CHAR = set("=+-*/<>|()[],:;!|&·")
# "\ frac" is a command the model split; "\ AC" is a LaTeX space before segment AC.
# Only a real command name may be joined back to the backslash.
_COMMAND_NAMES = frozenset("""
    frac dfrac tfrac sqrt vec overrightarrow overline underline widehat hat bar
    text textbf mathrm mathbb mathbf mathcal left right begin end boxed
    cdot times div pm mp le ge leq geq neq ne approx equiv sim cong
    angle triangle perp parallel circ degree prime
    in notin subset subseteq cup cap setminus emptyset varnothing forall exists
    to rightarrow leftarrow Rightarrow Leftrightarrow mapsto implies iff
    infty sum prod int lim limits log ln sin cos tan cot arcsin arccos arctan
    min max cdots ldots dots quad qquad overset underset binom
    alpha beta gamma delta epsilon varepsilon theta lambda mu pi rho sigma
    tau phi varphi omega Delta Omega Sigma Phi Pi
    """.split())


def repair_generation_latex(text: str) -> str:
    """Restore broken commands, drop stray backslashes, and wrap bare formulas."""
    if not text:
        return text
    cleaned = sanitize_latex_text(text) or ""
    parts: list[str] = []
    cursor = 0
    for match in _MATH_REGION.finditer(cleaned):
        parts.append(_repair_text(cleaned[cursor : match.start()]))
        parts.append(_collapse_spaced_commands(match.group()))
        cursor = match.end()
    parts.append(_repair_text(cleaned[cursor:]))
    return "".join(parts)


def repair_generated_item(question: GeneratedItem) -> GeneratedItem:
    """Repair every stored string the teacher or the student can see."""
    if isinstance(question, GeneratedMcq):
        return question.model_copy(
            update={
                "stem": repair_generation_latex(question.stem),
                "solution": repair_generation_latex(question.solution),
                "choices": [
                    choice.model_copy(
                        update={"content": repair_generation_latex(choice.content)}
                    )
                    for choice in question.choices
                ],
            }
        )
    if isinstance(question, GeneratedTrueFalse):
        return question.model_copy(
            update={
                "stem": repair_generation_latex(question.stem),
                "solution": repair_generation_latex(question.solution),
                "statements": [
                    statement.model_copy(
                        update={"content": repair_generation_latex(statement.content)}
                    )
                    for statement in question.statements
                ],
            }
        )
    return question.model_copy(
        update={
            "stem": repair_generation_latex(question.stem),
            "final_answer": repair_generation_latex(question.final_answer),
            "common_pitfalls": [
                repair_generation_latex(pitfall) for pitfall in question.common_pitfalls
            ],
            "solution_method": _repair_method(question.solution_method),
            "alternative_methods": [
                _repair_method(m) for m in question.alternative_methods
            ],
        }
    )


def _repair_text(text: str) -> str:
    return _wrap_bare_latex(_TEXT_LATEX_SPACE.sub(" ", text))


def _collapse_spaced_commands(region: str) -> str:
    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        return "\\" + name if name in _COMMAND_NAMES else " " + name

    return _SPACED_COMMAND.sub(replace, region)


def _wrap_bare_latex(text: str) -> str:
    if "\\" not in text:
        return text
    spans: list[tuple[int, int]] = []
    index = 0
    while index < len(text):
        if text[index] == "\\" and _command_end(text, index) != index:
            command_end = _command_end(text, index)
            start = _expand_left(text, index)
            end = _expand_right(text, command_end)
            spans.append((start, end))
            index = end
            continue
        index += 1
    if not spans:
        return text

    merged: list[tuple[int, int]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))

    pieces: list[str] = []
    cursor = 0
    for start, end in merged:
        pieces.append(text[cursor:start])
        formula = text[start:end]
        if formula and "$" not in formula and "\\(" not in formula:
            pieces.append(f"${formula}$")
        else:
            pieces.append(formula)
        cursor = end
    pieces.append(text[cursor:])
    return "".join(pieces)


def _expand_left(text: str, start: int) -> int:
    while start > 0:
        if text[start - 1] == "\n":
            break
        if text[start - 1] in " \t":
            gap = start - 1
            while gap > 0 and text[gap - 1] in " \t":
                gap -= 1
            if gap == 0 or text[gap - 1] == "\n":
                break
            token = _token_start(text, gap)
            if token == gap:
                break
            start = token
            continue
        token = _token_start(text, start)
        if token == start:
            break
        start = token
    return start


def _expand_right(text: str, end: int) -> int:
    length = len(text)
    while end < length:
        if text[end] == "\n":
            break
        if text[end] in " \t":
            gap = end
            while gap < length and text[gap] in " \t":
                gap += 1
            if gap >= length or text[gap] == "\n":
                break
            nxt = _consume_at(text, gap)
            if nxt == gap:
                break
            end = nxt
            continue
        nxt = _consume_at(text, end)
        if nxt == end:
            break
        end = nxt
    return end


def _token_start(text: str, end: int) -> int:
    if end <= 0:
        return end
    index = end - 1
    char = text[index]
    if char in " \t\n":
        return end
    if char == "}":
        start = _group_start(text, index, "{", "}")
        if start is None:
            return end
        return _command_before(text, start)
    if char == "]":
        start = _group_start(text, index, "[", "]")
        if start is None:
            return end
        return _command_before(text, start)
    if char.isdigit():
        cursor = index
        while cursor > 0 and text[cursor - 1].isdigit():
            cursor -= 1
        if cursor > 1 and text[cursor - 1] == "." and text[cursor - 2].isdigit():
            cursor -= 1
            while cursor > 0 and text[cursor - 1].isdigit():
                cursor -= 1
        return _command_before(text, cursor)
    if char.isascii() and char.isalpha():
        cursor = index
        while cursor > 0 and text[cursor - 1].isascii() and text[cursor - 1].isalpha():
            cursor -= 1
        if cursor > 0 and text[cursor - 1] == "\\":
            return cursor - 1
        if cursor != index or (cursor > 0 and text[cursor - 1].isalpha()):
            return end
        return cursor
    if char in "^_":
        return index
    if char in _FORMULA_CHAR:
        if index > 0 and text[index - 1] == "\\" and char in ",;:!":
            return index - 1
        return index
    return end


def _consume_at(text: str, index: int) -> int:
    length = len(text)
    if index >= length or text[index] == "\n":
        return index
    if text[index] == "\\" and index + 1 < length and text[index + 1].isalpha():
        return _command_end(text, index)
    if text[index] == "\\" and index + 1 < length and text[index + 1] in ",;:!":
        return index + 2
    if text[index] == "{":
        end = _group_end(text, index, "{", "}")
        return index if end is None else end
    if text[index] == "[":
        end = _group_end(text, index, "[", "]")
        return index if end is None else end
    if text[index] in "^_":
        nxt = index + 1
        if nxt >= length or text[nxt] in " \t\n":
            return index
        if text[nxt] in "{\\[":
            end = _consume_at(text, nxt)
            return index if end == nxt else end
        return nxt + 1
    if text[index].isdigit():
        cursor = index + 1
        while cursor < length and text[cursor].isdigit():
            cursor += 1
        if cursor + 1 < length and text[cursor] == "." and text[cursor + 1].isdigit():
            cursor += 1
            while cursor < length and text[cursor].isdigit():
                cursor += 1
        return cursor
    if text[index].isascii() and text[index].isalpha():
        previous = text[index - 1] if index > 0 else ""
        following = text[index + 1] if index + 1 < length else ""
        if (previous and previous.isalpha()) or (following and following.isalpha()):
            return index
        return index + 1
    if text[index] in _FORMULA_CHAR:
        return index + 1
    return index


def _command_end(text: str, index: int) -> int:
    if index >= len(text) or text[index] != "\\":
        return index
    if index + 1 >= len(text) or not text[index + 1].isalpha():
        return index
    cursor = index + 2
    while cursor < len(text) and text[cursor].isalpha():
        cursor += 1
    if cursor < len(text) and text[cursor] == "*":
        cursor += 1
    return cursor


def _command_before(text: str, index: int) -> int:
    cursor = index
    while cursor > 0 and text[cursor - 1].isascii() and text[cursor - 1].isalpha():
        cursor -= 1
    if cursor > 0 and text[cursor - 1] == "\\" and cursor != index:
        return cursor - 1
    return index


def _group_end(text: str, index: int, open_ch: str, close_ch: str) -> int | None:
    if index >= len(text) or text[index] != open_ch:
        return None
    depth = 0
    for cursor in range(index, len(text)):
        if text[cursor] == open_ch:
            depth += 1
        elif text[cursor] == close_ch:
            depth -= 1
            if depth == 0:
                return cursor + 1
    return None


def _group_start(text: str, index: int, open_ch: str, close_ch: str) -> int | None:
    depth = 0
    for cursor in range(index, -1, -1):
        if text[cursor] == close_ch:
            depth += 1
        elif text[cursor] == open_ch:
            depth -= 1
            if depth == 0:
                return cursor
    return None


def _repair_method(method: SolutionMethod) -> SolutionMethod:
    return method.model_copy(
        update={
            "method_name": repair_generation_latex(method.method_name),
            "checkpoints": [_repair_checkpoint(item) for item in method.checkpoints],
        }
    )


def _repair_checkpoint(checkpoint: SemanticCheckpoint) -> SemanticCheckpoint:
    explanation = checkpoint.detailed_explanation
    return checkpoint.model_copy(
        update={
            "name": repair_generation_latex(checkpoint.name),
            "expected_outcome": repair_generation_latex(checkpoint.expected_outcome),
            "criteria": repair_generation_latex(checkpoint.criteria or ""),
            "detailed_explanation": (
                repair_generation_latex(explanation) if explanation else explanation
            ),
        }
    )
