"""Classify a fully-cut exam question from its markers, not the first marker seen."""

from __future__ import annotations

import re
from enum import Enum
from typing import Literal

_MCQ_MIN_CHOICES = 2
_MCQ_MAX_CHOICES = 8
_SUB_MIN = 2
_ESSAY_VERBS = re.compile(
    r"(chứng minh|biện luận|lập bảng|tự luận|chứng tỏ)",
    re.IGNORECASE,
)
_STEM_START = re.compile(
    r"^(cho |tính|chứng minh|biện luận|tìm |vẽ )",
    re.IGNORECASE,
)
_MCQ_PROMPT = re.compile(
    r"(chọn đáp án|phương án|đáp án nào|bằng\s*:)",
    re.IGNORECASE,
)
_COMBINATION_CHOICE = re.compile(
    r"(?ix)"
    r"("
    r"\([a-d]\)(?:\s*,\s*\([a-d]\))+"
    r"|(?<![A-Za-z])[a-d](?![A-Za-z])"
    r"(?:\s*(?:,|và|/)\s*(?<![A-Za-z])[a-d](?![A-Za-z]))+"
    r"|tất cả(?:\s+đều)?(?:\s+(?:đúng|sai))?"
    r"|không\s+(?:ý|câu|mệnh đề|phát biểu)\s+nào"
    r"|đúng\s+hết|sai\s+hết"
    r"|chỉ\s+(?:\([a-d]\)|[a-d]|I{1,3}V?)"
    r"|\b(?:I|II|III|IV)\b(?:\s*(?:,|và|/)\s*\b(?:I|II|III|IV)\b)+"
    r"|bao nhiêu\s+(?:câu|ý|mệnh đề|phát biểu)"
    r")"
)


class InternalQuestionKind(str, Enum):
    """Internal structure before mapping to the public ``mcq`` | ``essay`` contract."""

    MCQ = "mcq"
    ESSAY = "essay"
    TRUE_FALSE = "true_false"
    UNKNOWN = "unknown"


def has_essay_evidence(stem: str) -> bool:
    """True when the stem looks like constructed response, not a lost MCQ prompt."""
    text = (stem or "").strip()
    if not text:
        return False
    if _MCQ_PROMPT.search(text):
        return False
    return bool(_ESSAY_VERBS.search(text) or _STEM_START.match(text))


def classify_cut_question(
    *,
    section_kind: str | None,
    choice_count: int,
    substatement_count: int,
    stem: str = "",
    has_list_item: bool = False,
    has_multiple_choice_parent: bool = False,
    sub_texts: list[str] | None = None,
    choice_texts: list[str] | None = None,
) -> InternalQuestionKind:
    """Return the internal kind of one question after the cut phase.

    Structure wins over section label. ``VẬN DỤNG CAO`` is not a type.
    ``a)/b)/c)/d)`` without an A–H layer that evaluates those statements is
    essay, even under a ĐÚNG SAI heading. Do not copy sub-tasks into choices.

    Args:
        section_kind: Title-derived type-words only (``mcq``, ``essay``,
            ``true_false``, ``short_answer``), never a purpose word.
        choice_count: Number of A–H choice candidates already collected.
        substatement_count: Number of (a)/(b) / list_item statements.
        stem: Stem text used to detect essay verbs.
        has_list_item: True when Mathpix tagged a ``list_item`` in this question.
        has_multiple_choice_parent: True when a choice sits under a
            ``multiple_choice_block`` wrapper.
        sub_texts: a)/b) statement or sub-task bodies.
        choice_texts: A–H option bodies, used to detect combination TF.

    Returns:
        Internal kind. Public mapping is ``mcq`` for MCQ and true/false,
        ``essay`` for essay / short answer, and UNKNOWN stays ambiguous.
    """
    has_mcq_choices = _MCQ_MIN_CHOICES <= choice_count <= _MCQ_MAX_CHOICES
    has_subs = substatement_count >= _SUB_MIN
    essay_section = section_kind in {"essay", "short_answer"}
    stem_essay = has_essay_evidence(stem)

    if has_mcq_choices:
        if has_subs and _choices_evaluate_statements(choice_texts):
            return InternalQuestionKind.TRUE_FALSE
        return InternalQuestionKind.MCQ
    if has_list_item and has_multiple_choice_parent:
        return InternalQuestionKind.MCQ
    if has_subs:
        return InternalQuestionKind.ESSAY
    if essay_section or stem_essay:
        return InternalQuestionKind.ESSAY
    return InternalQuestionKind.UNKNOWN


def _choices_evaluate_statements(choice_texts: list[str] | None) -> bool:
    """True when A–H options pick which a–d / I–IV statements are correct."""
    hits = 0
    for text in choice_texts or []:
        if _COMBINATION_CHOICE.search(text or ""):
            hits += 1
    return hits >= 2


def public_question_type(kind: InternalQuestionKind) -> Literal["mcq", "essay"] | None:
    """Map internal kind to the BE/FE contract ``mcq`` | ``essay``."""
    if kind is InternalQuestionKind.UNKNOWN:
        return None
    if kind is InternalQuestionKind.TRUE_FALSE:
        return "mcq"
    if kind is InternalQuestionKind.MCQ:
        return "mcq"
    return "essay"
