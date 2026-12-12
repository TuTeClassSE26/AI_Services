"""Reject copied samples, broken formulas, and near-duplicate stems."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from app.schemas.assignment_generation import (
    GeneratedEssay,
    GeneratedMcq,
    GeneratedTrueFalse,
    VerificationStatus,
)
from app.services.assignment_generation.pattern_fingerprint import (
    PATTERN_DRIFT,
    SAME_PROBLEM_PATTERN,
    pattern_fingerprint,
    patterns_similar,
)

GeneratedItem = GeneratedMcq | GeneratedTrueFalse | GeneratedEssay
NO_COMPATIBLE_CHECKER = "no compatible checker"
_NEAR_COPY_THRESHOLD = 0.9
_TASK = re.compile(
    r"(\?|chọn|tìm|giải|xác định|viết|kiểm tra|chứng minh|xác nhận|tính|"
    r"cho biết|có thuộc|quan hệ|rút gọn|so sánh|phân tích|biến đổi|trục căn|"
    r"khử mẫu|đưa thừa số|thực hiện|sắp xếp|vẽ|điền|nêu|hãy|lập|ước lượng|"
    r"biểu diễn|nhận xét|đúng hay sai|khẳng định|áp dụng)",
    re.IGNORECASE,
)
_PADDING = re.compile(r"(\\text\{\s*\}\s*){3,}|[ \t]{12,}")
_FAKE_RELATION = re.compile(r"(.+?)(\\(?:rightarrow|notin))(.+)", re.DOTALL)
_ALGEBRAIC = re.compile(r"\d|[+\-]|\\frac")
_SET_OR_MAP = re.compile(r"\\subset|\\subseteq|\\cup|\\cap|\\\{")

STEM_HAS_NO_TASK = "stem does not ask a task"
LATEX_UNBALANCED = "latex braces or dollar signs are unbalanced"
NEAR_COPY = "stem is too close to a retrieved sample problem"
FORMULA_PADDING = "repeated formula padding"
FAKE_RELATION = "formula uses a non-relation between expressions"
OPTIONS_INVALID = "options are incomplete or duplicated"

FORM_REASONS = {
    STEM_HAS_NO_TASK,
    LATEX_UNBALANCED,
    NEAR_COPY,
    FORMULA_PADDING,
    FAKE_RELATION,
    OPTIONS_INVALID,
    SAME_PROBLEM_PATTERN,
    PATTERN_DRIFT,
    # Must match llm_review_fix constants (no import — avoid cycle).
    "essay_stem_invalid",
    "multiple_valid_choices",
    "missing_correct_choice",
}


def check_question_quality(
    stem: str,
    source_problems: list[str],
    *,
    parts: list[str] | None = None,
    labels: list[str] | None = None,
    expected_part_count: int | None = None,
) -> list[str]:
    """Return form reasons that should trigger another write."""
    reasons: list[str] = []
    texts = [stem, *(parts or [])]
    if not _TASK.search(unicodedata.normalize("NFC", stem)):
        reasons.append(STEM_HAS_NO_TASK)
    if any(not _latex_is_balanced(text) for text in texts):
        reasons.append(LATEX_UNBALANCED)
    if any(_PADDING.search(text) for text in texts):
        reasons.append(FORMULA_PADDING)
    if any(_formula_uses_fake_relation(text) for text in texts):
        reasons.append(FAKE_RELATION)
    if _options_are_invalid(parts, labels, expected_part_count):
        reasons.append(OPTIONS_INVALID)
    for problem in source_problems:
        if _is_near_copy(stem, problem):
            reasons.append(NEAR_COPY)
            break
    return reasons


def flag_in_assignment_duplicates(questions: list[GeneratedItem]) -> None:
    """Mark a later question when its stem repeats an earlier one in the same paper."""
    for index, question in enumerate(questions):
        for earlier in questions[:index]:
            if _is_near_copy(question.stem, earlier.stem):
                question.verification_status = VerificationStatus.NEEDS_REVIEW
                reason = "duplicate within assignment"
                if reason not in question.reject_reasons:
                    question.reject_reasons.append(reason)
                break


def flag_in_assignment_pattern_collisions(questions: list[GeneratedItem]) -> None:
    """Mark later items that share the same survey pattern as an earlier item."""
    seen: list[GeneratedItem] = []
    for question in questions:
        fingerprint = pattern_fingerprint(question.stem)
        if not fingerprint:
            continue
        collided = any(
            patterns_similar(question.stem, earlier.stem) for earlier in seen
        )
        if collided:
            question.verification_status = VerificationStatus.NEEDS_REVIEW
            if SAME_PROBLEM_PATTERN not in question.reject_reasons:
                question.reject_reasons.append(SAME_PROBLEM_PATTERN)
        else:
            seen.append(question)


def _options_are_invalid(
    parts: list[str] | None,
    labels: list[str] | None,
    expected_part_count: int | None,
) -> bool:
    if expected_part_count is not None and (
        parts is None or len(parts) != expected_part_count
    ):
        return True
    if labels is not None:
        normalized_labels = [label.strip().upper() for label in labels]
        if len(normalized_labels) != len(set(normalized_labels)):
            return True
    if parts:
        normalized_parts = [_normalize(part) for part in parts]
        if any(not part for part in normalized_parts):
            return True
        if len(normalized_parts) != len(set(normalized_parts)):
            return True
    return False


def _formula_uses_fake_relation(text: str) -> bool:
    for span in re.findall(r"\$([^$]*)\$", text):
        match = _FAKE_RELATION.search(span)
        if match is None:
            continue
        left, _operator, right = match.groups()
        if ":" in left or _SET_OR_MAP.search(span):
            continue
        if _ALGEBRAIC.search(left) and _ALGEBRAIC.search(right):
            return True
    return False


def _is_near_copy(
    left: str, right: str, threshold: float = _NEAR_COPY_THRESHOLD
) -> bool:
    normalized_left = _normalize(left)
    normalized_right = _normalize(right)
    if not normalized_left or not normalized_right:
        return False
    if normalized_left == normalized_right:
        return True
    return SequenceMatcher(None, normalized_left, normalized_right).ratio() >= threshold


def _normalize(text: str) -> str:
    collapsed = text.lower().replace("$", "")
    collapsed = re.sub(r"\s+", " ", collapsed)
    return collapsed.strip()


def _latex_is_balanced(text: str) -> bool:
    return text.count("{") == text.count("}") and text.count("$") % 2 == 0
