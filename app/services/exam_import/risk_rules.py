"""Pluggable risk evaluation rules for exam import document blocks."""

import re
from typing import Protocol

from app.schemas.exam_imports import (
    BlockType,
    DocumentBlock,
    ReviewIssue,
    ReviewIssueType,
    RiskSeverity,
)


class RiskRule(Protocol):
    """Protocol representing a single deterministic risk evaluation rule."""

    def evaluate_block(self, block: DocumentBlock) -> list[ReviewIssue]:
        """Evaluate a single document block and return detected review issues.

        Args:
            block: Normalized document block to inspect.

        Returns:
            List of detected review issues.
        """
        ...


class EmptyBlockAnomalyRule:
    """Detects empty or anomalous document blocks missing text and candidates."""

    def evaluate_block(self, block: DocumentBlock) -> list[ReviewIssue]:
        has_text = bool((block.text or "").strip())
        has_candidates = bool(block.candidates)

        is_anomalous = False
        if block.block_type in (BlockType.TEXT, BlockType.FORMULA):
            is_anomalous = not has_text and not has_candidates
        elif block.block_type in (BlockType.IMAGE, BlockType.TABLE):
            is_anomalous = not has_text and not has_candidates and block.bbox is None
        else:
            is_anomalous = not has_text and not has_candidates

        if is_anomalous:
            return [
                ReviewIssue(
                    page_number=block.page_number,
                    block_id=block.block_id,
                    bbox=block.bbox,
                    issue_type=ReviewIssueType.STRUCTURE_ANOMALY,
                    severity=RiskSeverity.LOW,
                    message="Block has no text content or extraction candidates",
                )
            ]
        return []


class LowConfidenceRule:
    """Detects OCR or extraction candidates below a confidence score threshold."""

    def __init__(self, confidence_threshold: float = 0.75) -> None:
        self._confidence_threshold = confidence_threshold

    def evaluate_block(self, block: DocumentBlock) -> list[ReviewIssue]:
        low_conf_candidates = [
            c
            for c in block.candidates
            if c.confidence is not None and c.confidence < self._confidence_threshold
        ]
        if low_conf_candidates:
            return [
                ReviewIssue(
                    page_number=block.page_number,
                    block_id=block.block_id,
                    bbox=block.bbox,
                    issue_type=ReviewIssueType.LOW_CONFIDENCE,
                    severity=RiskSeverity.MEDIUM,
                    message=f"Candidate confidence below threshold ({self._confidence_threshold})",
                    candidates=low_conf_candidates,
                )
            ]
        return []


class CandidateConflictRule:
    """Detects value disagreements among candidates from the same or multiple sources."""

    _PLACEHOLDER_VALUES = frozenset(
        {
            "",
            "[formula]",
            ":formula:",
        }
    )

    def evaluate_block(self, block: DocumentBlock) -> list[ReviewIssue]:
        decision = (block.metadata or {}).get("formula_decision")
        if decision in {"lock", "not_formula"}:
            return []

        if len(block.candidates) <= 1:
            return []

        comparable = [
            self._normalize_text(c.value)
            for c in block.candidates
            if not self._is_placeholder(c.value)
        ]
        # Drop empty after normalize (whitespace-only / braces-only noise).
        comparable = [value for value in comparable if value]
        distinct_values = list(dict.fromkeys(comparable))
        if len(distinct_values) <= 1:
            return []

        distinct_sources = list(dict.fromkeys(c.source for c in block.candidates))
        issue_type = (
            ReviewIssueType.FORMULA_CONFLICT
            if block.block_type == BlockType.FORMULA
            else ReviewIssueType.IDENTITY_CONFLICT
        )

        if len(distinct_sources) > 1:
            sources_str = ", ".join(str(s) for s in distinct_sources)
            msg = (
                f"Conflicting candidate values across multiple sources ({sources_str})"
            )
        else:
            source_name = distinct_sources[0] if distinct_sources else "unknown"
            msg = f"Conflicting candidate values produced by source ({source_name})"

        return [
            ReviewIssue(
                page_number=block.page_number,
                block_id=block.block_id,
                bbox=block.bbox,
                issue_type=issue_type,
                severity=RiskSeverity.HIGH,
                message=msg,
                candidates=block.candidates,
            )
        ]

    @classmethod
    def _is_placeholder(cls, text: str) -> bool:
        stripped = (text or "").strip().casefold()
        return stripped in cls._PLACEHOLDER_VALUES

    @staticmethod
    def _normalize_text(text: str) -> str:
        """Normalize LaTeX/text for equality checks only (does not rewrite candidates)."""
        value = re.sub(r"\s+", "", (text or "").strip())
        # x^2 ≡ x^{2}; collapse single-token braces repeatedly.
        previous = None
        while previous != value:
            previous = value
            value = re.sub(r"\^\{([^{}]+)\}", r"^\1", value)
            value = re.sub(r"_\{([^{}]+)\}", r"_\1", value)
            value = re.sub(r"\{([^{}]+)\}", r"\1", value)
        return value


class UnbalancedLatexRule:
    """Detects unbalanced brackets, braces, and math delimiters in formulas/LaTeX."""

    def evaluate_block(self, block: DocumentBlock) -> list[ReviewIssue]:
        texts_to_check: list[str] = []

        if block.block_type == BlockType.FORMULA and block.text:
            texts_to_check.append(block.text)

        for candidate in block.candidates:
            if block.block_type == BlockType.FORMULA or "\\" in candidate.value:
                texts_to_check.append(candidate.value)

        # Use dict.fromkeys for deterministic insertion order
        for content in dict.fromkeys(texts_to_check):
            if not self._is_latex_balanced(content):
                return [
                    ReviewIssue(
                        page_number=block.page_number,
                        block_id=block.block_id,
                        bbox=block.bbox,
                        issue_type=ReviewIssueType.INVALID_LATEX,
                        severity=RiskSeverity.HIGH,
                        message=f"Unbalanced braces or invalid LaTeX syntax in expression: {content}",
                        candidates=block.candidates,
                    )
                ]

        return []

    @staticmethod
    def _is_latex_balanced(text: str) -> bool:
        stack: list[str] = []
        pairs = {"{": "}", "[": "]", "(": ")"}
        in_escape = False

        dollar_count = 0
        for char in text:
            if in_escape:
                in_escape = False
                continue

            if char == "\\":
                in_escape = True
                continue

            if char == "$":
                dollar_count += 1
                continue

            if char in pairs:
                stack.append(char)
            elif char in pairs.values():
                if not stack:
                    return False
                top = stack.pop()
                if pairs[top] != char:
                    return False

        return not stack and (dollar_count % 2 == 0)


class OcrGarbageLatexRule:
    """Flag nested scriptstyle / nonsense mathrm even when rules locked a value."""

    def evaluate_block(self, block: DocumentBlock) -> list[ReviewIssue]:
        from app.services.exam_import.formula_decision import looks_like_ocr_garbage

        if block.block_type != BlockType.FORMULA:
            return []
        chosen = (block.metadata or {}).get("chosen_latex") or ""
        texts = [chosen, block.text or ""]
        texts.extend(c.value for c in block.candidates)
        for content in dict.fromkeys(t for t in texts if t):
            if looks_like_ocr_garbage(content):
                return [
                    ReviewIssue(
                        page_number=block.page_number,
                        block_id=block.block_id,
                        bbox=block.bbox,
                        issue_type=ReviewIssueType.INVALID_LATEX,
                        severity=RiskSeverity.HIGH,
                        message="OCR garbage LaTeX (nested scriptstyle / nonsense mathrm)",
                        candidates=block.candidates,
                        metadata={"formula_decision": (block.metadata or {}).get(
                            "formula_decision"
                        )},
                    )
                ]
        return []


def get_default_risk_rules(
    confidence_threshold: float = 0.75,
) -> tuple[RiskRule, ...]:
    """Construct the standard tuple of deterministic risk rules."""
    return (
        EmptyBlockAnomalyRule(),
        LowConfidenceRule(confidence_threshold=confidence_threshold),
        CandidateConflictRule(),
        UnbalancedLatexRule(),
        OcrGarbageLatexRule(),
    )
