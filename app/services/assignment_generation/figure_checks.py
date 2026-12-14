"""Check the keyed answer of a figure question against the figure itself, without the model.

When the item asks one length or angle and the figure's data fix the points involved (a
solved plane construction, a pyramid or prism given by its lengths, points in Oxy/Oxyz),
the keyed answer must equal the value measured on the figure. The construction a level
needs is checked by ``figures.complexity``.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass

from app.schemas.assignment_generation import (
    GeneratedEssay,
    GeneratedMcq,
    GeneratedTrueFalse,
    VerificationStatus,
)
from app.services.assignment_generation.figures.claims import judge_figure_claim
from app.services.assignment_generation.figures.measure import figure_points
from app.services.assignment_generation.numeric_checks import _eval_latex_expr

FIGURE_ANSWER_MISMATCH = "figure_answer_mismatch"
FIGURE_BELOW_DIFFICULTY = "figure_below_difficulty"
# The stem leans on a relation ("hệ thức vectơ đã cho") that only the hidden figure data hold.
STEM_REFERENCES_HIDDEN_DATA = "stem_references_hidden_data"

# ---------------------------------------------------------------------------
# Answer against the solved figure
# ---------------------------------------------------------------------------

_PT = r"[A-Z](?:'|\d)?"
# Named segments of a triangle: "độ dài đường cao AH" asks for the length AH.
_SEGMENT = r"đường\s+(?:cao|trung\s+tuyến|phân\s+giác)"
# Words match in any case; point names stay upper case.
_LENGTH_ASK = re.compile(
    rf"(?i:độ\s+dài(?:\s+(?:của\s+)?(?:đoạn(?:\s+thẳng)?|cạnh|dây|{_SEGMENT}))?|đoạn(?:\s+thẳng)?|cạnh|dây|{_SEGMENT})\s+({_PT})({_PT})\b"
    rf"|(?i:\btính)\s+({_PT})({_PT})\b",
)
_ANGLE_ASK = re.compile(rf"(?i:góc)\s+({_PT})({_PT})({_PT})\b")
_TASK = re.compile(
    r"(?:^|[.?!:]\s*|\b[a-e]\)\s*)(?:hãy\s+)?(?:tính|tìm|xác\s+định|cho\s+biết|hỏi)\b[^.?!]*|[^.?!]*\bbằng\s*(?:bao\s+nhiêu|\?|:)",
    re.IGNORECASE,
)
_COMPOSITE_ASK = re.compile(
    r"tỉ\s+số|diện\s+tích|chu\s+vi|tổng|hiệu|tích\s+|bình\s+phương|bán\s+kính|thể\s+tích|giá\s+trị\s+(?:lớn|nhỏ)",
    re.IGNORECASE,
)
_MATH = re.compile(r"\$([^$]+)\$")
_PLAIN_NUMBER = re.compile(
    r"(?<![\w.])(?:\d+(?:[.,]\d+)?)?(?:\s*/\s*\d+(?:[.,]\d+)?)?(?:\s*√\s*\d+(?:[.,]\d+)?)?"
    r"(?:\s*/\s*\d+(?:[.,]\d+)?)?"
)
# a, a/b, a√r, √r, a/b√r, a√r/b
_PLAIN_PARTS = re.compile(
    r"^(\d+(?:\.\d+)?)?(?:/(\d+(?:\.\d+)?))?(?:√(\d+(?:\.\d+)?))?(?:/(\d+(?:\.\d+)?))?$"
)


@dataclass(frozen=True, slots=True)
class AskedQuantity:
    """One length or angle the item asks for."""

    kind: str  # "length" or "angle"
    points: tuple[str, ...]


def asked_quantity(stem: str) -> AskedQuantity | None:
    """The single length or angle the last task sentence asks for, if it names exactly one."""
    text = unicodedata.normalize("NFC", stem).replace("$", " ")
    text = re.sub(
        r"\\(?:widehat|hat|angle)\s*\{?\s*([A-Z'0-9 ]+?)\s*\}?(?=\W)", r"góc \1", text
    )
    text = text.replace("∠", "góc ")
    tasks = [match.group(0) for match in _TASK.finditer(text)]
    if not tasks:
        return None
    task = tasks[-1]
    if _COMPOSITE_ASK.search(task):
        return None  # a ratio, area, sum... is not the single measured value
    angles = {tuple(m.groups()) for m in _ANGLE_ASK.finditer(task)}
    lengths = set()
    for match in _LENGTH_ASK.finditer(task):
        pair = tuple(name for name in match.groups() if name)
        if len(pair) == 2 and pair[0] != pair[1]:
            lengths.add(pair)
    if len(angles) == 1 and not lengths:
        return AskedQuantity("angle", next(iter(angles)))
    if len(lengths) == 1 and not angles:
        return AskedQuantity("length", next(iter(lengths)))
    return None


def figure_value(figure_source: str, quantity: AskedQuantity) -> float | None:
    """Exact value of an asked length or angle on the figure.

    Args:
        figure_source: The figure (a plane construction or a figure description).
        quantity: The length or angle the item asks for.

    Returns:
        The value (degrees for an angle), or None when the figure does not fix it.
    """
    points = figure_points(figure_source)
    if points is None or any(name not in points for name in quantity.points):
        return None
    coordinates = [points[name] for name in quantity.points]
    if quantity.kind == "length":
        first, second = coordinates
        return math.dist(first, second)
    first, vertex, second = coordinates
    u = [a - b for a, b in zip(first, vertex, strict=False)]
    w = [a - b for a, b in zip(second, vertex, strict=False)]
    norms = math.hypot(*u) * math.hypot(*w)
    if norms < 1e-12:
        return None
    cosine = sum(a * b for a, b in zip(u, w, strict=True)) / norms
    return math.degrees(math.acos(max(-1.0, min(1.0, cosine))))


def expected_figure_value(
    stem: str, figure_source: str | None
) -> tuple[AskedQuantity, float] | None:
    """The single quantity the stem asks for and its value on the solved figure, when both are known."""
    if not figure_source:
        return None
    quantity = asked_quantity(stem)
    if quantity is None:
        return None
    value = figure_value(figure_source, quantity)
    return None if value is None else (quantity, value)


def answer_matches(text: str | None, expected: float) -> bool | None:
    """Whether an answer text states the expected value; None when it holds no readable number."""
    values = numeric_values(text or "")
    if not values:
        return None
    return any(_same(value, expected) for value in values)


def _plain_value(token: str) -> float | None:
    match = _PLAIN_PARTS.match(token.replace(",", ".").replace(" ", ""))
    if match is None or not token.strip():
        return None
    whole, inner_denominator, radicand, outer_denominator = match.groups()
    if whole is None and radicand is None:
        return None
    value = float(whole) if whole is not None else 1.0
    for denominator in (inner_denominator, outer_denominator):
        if denominator is not None:
            if float(denominator) == 0:
                return None
            value /= float(denominator)
    if radicand is not None:
        value *= math.sqrt(float(radicand))
    return value


def numeric_values(text: str) -> list[float]:
    """Numbers written in a choice or answer: LaTeX math first, then plain numbers."""
    values: list[float] = []
    for expression in _MATH.findall(text or ""):
        cleaned = re.sub(
            r"\\(?:text|mathrm)\{[^}]*\}|\^\s*\{?\\circ\}?|°|\\,|cm|dm|mm",
            "",
            expression,
        )
        for part in re.split(r"=|\\approx|≈", cleaned):
            value = _eval_latex_expr(part.strip()) if part.strip() else None
            if value is not None and math.isfinite(value):
                values.append(value)
    plain = _MATH.sub(" ", text or "")
    for token in _PLAIN_NUMBER.findall(plain):
        if not re.search(r"\d", token):
            continue
        try:
            value = _plain_value(token)
        except (ValueError, ZeroDivisionError):
            continue
        if value is not None:
            values.append(value)
    return values


def _same(left: float, right: float) -> bool:
    return abs(left - right) <= 1e-3 * max(1.0, abs(right))


Item = GeneratedMcq | GeneratedTrueFalse | GeneratedEssay


def _flag(question: Item, reason: str) -> Item:
    reasons = list(question.reject_reasons)
    if reason not in reasons:
        reasons.append(reason)
    return question.model_copy(
        update={
            "verification_status": VerificationStatus.NEEDS_REVIEW,
            "reject_reasons": reasons,
        }
    )


def _mismatch(question: Item) -> Item:
    return _flag(question, FIGURE_ANSWER_MISMATCH)


# "D là điểm được xác định bởi hệ thức vectơ đã cho": a relation the student never reads.
_GIVEN_RELATION = re.compile(
    r"(?:hệ\s+thức|đẳng\s+thức|điều\s+kiện|biểu\s+thức|công\s+thức)(?:\s+vect[oơ])?\s+"
    r"(?:đã\s+(?:cho|nêu|biết)|nêu\s+trên|ở\s+trên|cho\s+trước|trên\s+hình|trong\s+hình)",
    re.IGNORECASE,
)


def stem_references_hidden_data(stem: str) -> bool:
    """True when the stem points at a given relation that the stem itself never states.

    A figure shows points, segments and vectors, not an equality between vectors; a stem
    that says the relation was given must write it.
    """
    from app.services.assignment_generation.figure_first import split_figure_data

    text = unicodedata.normalize("NFC", split_figure_data(stem or ""))
    return bool(_GIVEN_RELATION.search(text)) and "=" not in text


_FALSE_ASK = re.compile(
    r"(?:mệnh\s+đề|khẳng\s+định|đẳng\s+thức|kết\s+luận|phát\s+biểu)\s+(?:nào\s+)?(?:sau\s+đây\s+)?"
    r"(?:là\s+)?(?:sai|không\s+đúng)",
    re.IGNORECASE,
)


def _claim_key_mismatch(
    question: Item, points: dict[str, tuple[float, ...]] | None
) -> bool:
    """Whether a vector/coordinate claim in the key disagrees with the solved figure."""
    if not points:
        return False
    if isinstance(question, GeneratedTrueFalse):
        for statement in question.statements:
            if statement.is_correct is None:
                continue
            verdict = judge_figure_claim(statement.content, points)
            if verdict is not None and verdict != statement.is_correct:
                return True
        return False
    if not isinstance(question, GeneratedMcq) or not question.correct_labels:
        return False
    wanted = not _FALSE_ASK.search(unicodedata.normalize("NFC", question.stem))
    verdicts = {
        choice.label: judge_figure_claim(choice.content, points)
        for choice in question.choices
    }
    keyed = [verdicts.get(label) for label in question.correct_labels]
    if any(verdict is not None and verdict != wanted for verdict in keyed):
        return True  # the keyed claim is false on the figure
    others = [
        v for label, v in verdicts.items() if label not in question.correct_labels
    ]
    if any(verdict == wanted for verdict in others):
        return True  # another choice is the right one (or a second right one)
    # Every choice judged and none is right: no correct option.
    return all(v is not None for v in verdicts.values()) and not any(
        v == wanted for v in verdicts.values()
    )


def check_figure_answer(question: Item, figure_source: str | None) -> Item:
    """Mark the item for review when its key disagrees with the solved figure.

    Three checks, each skipped when it cannot read the item:
    - an MCQ or essay that asks exactly one length or angle fixed by the figure: the keyed
      value must equal the measured one;
    - vector or coordinate claims (an MCQ choice, a true/false statement) about points the
      figure fixes: the key must agree with the exact computation;
    - a stem that refers to a relation "đã cho" that only the hidden figure data hold is
      not self-contained for the student.
    """
    if figure_source and stem_references_hidden_data(question.stem):
        question = _flag(question, STEM_REFERENCES_HIDDEN_DATA)
    points = figure_points(figure_source) if figure_source else None
    if _claim_key_mismatch(question, points):
        return _mismatch(question)
    if isinstance(question, GeneratedTrueFalse):
        return question
    found = expected_figure_value(question.stem, figure_source)
    if found is None:
        return question
    expected = found[1]
    if isinstance(question, GeneratedMcq):
        if len(question.correct_labels) != 1:
            return question
        keyed = next(
            (
                choice
                for choice in question.choices
                if choice.label == question.correct_labels[0]
            ),
            None,
        )
        matches = answer_matches(keyed.content, expected) if keyed else None
    else:
        matches = answer_matches(question.final_answer, expected)
    return _mismatch(question) if matches is False else question
