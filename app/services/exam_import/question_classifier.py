"""Classify a fully-cut exam question from its markers, not the first marker seen."""

from __future__ import annotations

import re
from enum import StrEnum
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
_ESSAY_SUBTASK = re.compile(
    r"(?i)^\s*(?:tính|chứng minh|biện luận|tìm|vẽ|khảo sát|lập bảng|chứng tỏ)\b",
)


class InternalQuestionKind(StrEnum):
    """Internal structure before the public ``mcq`` | ``true_false`` | ``essay`` contract."""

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
    Declarative ``a)/b)/c)/d)`` claims without an A–D combination layer are
    true/false. Sub-tasks that start with tính, chứng minh, or biện luận stay
    essay. A–D options that pick which statements are correct stay MCQ.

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
        Internal kind. Public mapping is ``mcq``, ``true_false``, or ``essay``.
        UNKNOWN stays ambiguous.
    """
    has_mcq_choices = _MCQ_MIN_CHOICES <= choice_count <= _MCQ_MAX_CHOICES
    has_subs = substatement_count >= _SUB_MIN
    essay_section = section_kind in {"essay", "short_answer"}
    true_false_section = section_kind == "true_false"
    stem_essay = has_essay_evidence(stem)
    essay_tasks = _subs_are_essay_tasks(sub_texts)

    if has_mcq_choices:
        return InternalQuestionKind.MCQ
    if has_list_item and has_multiple_choice_parent:
        return InternalQuestionKind.MCQ
    if has_subs and essay_tasks:
        return InternalQuestionKind.ESSAY
    if has_subs:
        if essay_section and not true_false_section:
            return InternalQuestionKind.ESSAY
        return InternalQuestionKind.TRUE_FALSE
    if true_false_section:
        return InternalQuestionKind.TRUE_FALSE
    if essay_section or stem_essay:
        return InternalQuestionKind.ESSAY
    return InternalQuestionKind.UNKNOWN


def _subs_are_essay_tasks(sub_texts: list[str] | None) -> bool:
    """True when a)/b) lines are constructed-response tasks, not claims."""
    texts = [text.strip() for text in (sub_texts or []) if text and text.strip()]
    if not texts:
        return False
    return any(_ESSAY_SUBTASK.match(text) for text in texts)


def public_question_type(
    kind: InternalQuestionKind,
) -> Literal["mcq", "essay", "true_false"] | None:
    """Map internal kind to ``mcq`` | ``true_false`` | ``essay``."""
    if kind is InternalQuestionKind.UNKNOWN:
        return None
    if kind is InternalQuestionKind.TRUE_FALSE:
        return "true_false"
    if kind is InternalQuestionKind.MCQ:
        return "mcq"
    return "essay"
