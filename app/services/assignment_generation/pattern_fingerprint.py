"""Generic problem-pattern fingerprints for diversity and constrained retry."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

_PATTERN_SIMILARITY = 0.82
_DIGIT = re.compile(r"\d+(?:[.,]\d+)?")
_LATEX = re.compile(r"\$[^$]*\$")
_COORDS = re.compile(r"\(\s*#\s*[;,]\s*#\s*\)")
_SPACE = re.compile(r"\s+")

PATTERN_DRIFT = "pattern_drift"
SAME_PROBLEM_PATTERN = "same_problem_pattern"


def normalize_pattern_text(stem: str) -> str:
    """Strip numbers/coords/noise so stems of the same survey pattern align."""
    text = (stem or "").lower().replace("$", " ")
    text = _LATEX.sub(" math ", text)
    text = _DIGIT.sub("#", text)
    text = _COORDS.sub("(#;#)", text)
    text = re.sub(r"[^\w\s#;:.,()\-+=*/]", " ", text, flags=re.UNICODE)
    return _SPACE.sub(" ", text).strip()


def pattern_fingerprint(stem: str) -> str:
    """Stable short key for a stem's problem pattern (not exact wording)."""
    normalized = normalize_pattern_text(stem)
    if not normalized:
        return ""
    return normalized[:180]


def patterns_similar(
    left: str, right: str, *, threshold: float = _PATTERN_SIMILARITY
) -> bool:
    """Compare normalized question patterns for similarity."""
    a = pattern_fingerprint(left)
    b = pattern_fingerprint(right)
    if not a or not b:
        return False
    if a == b:
        return True
    return SequenceMatcher(None, a, b).ratio() >= threshold


def fingerprints_similar(
    left_fp: str,
    right_fp: str,
    *,
    threshold: float = _PATTERN_SIMILARITY,
) -> bool:
    """Compare two question fingerprints for similarity."""
    if not left_fp or not right_fp:
        return False
    if left_fp == right_fp:
        return True
    return SequenceMatcher(None, left_fp, right_fp).ratio() >= threshold


def concepts_from_prompt(prompt_text: str, *, limit: int = 8) -> list[str]:
    """Extract concept cues from a question prompt."""
    concepts: list[str] = []
    seen: set[str] = set()
    for line in (prompt_text or "").splitlines():
        if not line.startswith("Concept:"):
            continue
        concept = line.removeprefix("Concept:").strip()
        if not concept or concept in seen:
            continue
        seen.add(concept)
        concepts.append(concept)
        if len(concepts) >= limit:
            break
    return concepts


def methods_from_prompt(prompt_text: str, *, limit: int = 8) -> list[str]:
    """Extract solution method cues from a question prompt."""
    methods: list[str] = []
    seen: set[str] = set()
    for line in (prompt_text or "").splitlines():
        if not line.startswith("Method:"):
            continue
        method = line.removeprefix("Method:").strip()
        if not method or method in seen:
            continue
        seen.add(method)
        methods.append(method)
        if len(methods) >= limit:
            break
    return methods


def pick_locked_concept(
    prompt_text: str,
    *,
    preferred_stem: str | None = None,
    avoid_fingerprints: list[str] | None = None,
) -> str:
    """Choose a concept/method lock for a repair slot.

    Prefer a concept whose text is closest to the failed stem; otherwise the first
    Concept that is not already represented by avoid fingerprints.
    """
    concepts = concepts_from_prompt(prompt_text)
    methods = methods_from_prompt(prompt_text)
    candidates = concepts or methods
    if not candidates:
        return pattern_fingerprint(preferred_stem or "") or ""

    avoid = avoid_fingerprints or []
    if preferred_stem:
        stem_fp = pattern_fingerprint(preferred_stem)
        best = candidates[0]
        best_score = -1.0
        for candidate in candidates:
            score = SequenceMatcher(
                None, stem_fp, normalize_pattern_text(candidate)[:180]
            ).ratio()
            if score > best_score:
                best_score = score
                best = candidate
        return best

    for candidate in candidates:
        cand_fp = normalize_pattern_text(candidate)[:180]
        if any(fingerprints_similar(cand_fp, other) for other in avoid):
            continue
        return candidate
    return candidates[0]
