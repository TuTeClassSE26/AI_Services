"""Rule-based risk evaluator for exam import document blocks."""

import re

from app.schemas.exam_imports import (
    BlockType,
    Candidate,
    DocumentBlock,
    ReviewIssue,
    ReviewIssueType,
    RiskSeverity,
)


class RuleBasedRiskEvaluator:
    """Evaluates risks on normalized document blocks using deterministic rules.

    Implements the ``RiskEvaluator`` protocol from ``app.services.exam_import_stages``.
    Detects empty/anomalous blocks, low confidence OCR/extraction candidates,
    disagreements between multi-source candidates, and unbalanced LaTeX syntax.

    Args:
        confidence_threshold: Minimum confidence score (0.0 to 1.0) below which
            a candidate is flagged as low confidence. Defaults to 0.75.
    """

    def __init__(self, confidence_threshold: float = 0.75) -> None:
        self._confidence_threshold = confidence_threshold

    async def evaluate(self, blocks: list[DocumentBlock]) -> list[ReviewIssue]:
        """Evaluate deterministic risks on normalized document blocks.

        Args:
            blocks: List of normalized document blocks to inspect.

        Returns:
            List of detected review issues, preserving block positions and candidates.
        """
        issues: list[ReviewIssue] = []

        for block in blocks:
            # 1. Structure / Empty anomaly check
            if not block.text and not block.candidates:
                issues.append(
                    ReviewIssue(
                        page_number=block.page_number,
                        block_id=block.block_id,
                        bbox=block.bbox,
                        issue_type=ReviewIssueType.STRUCTURE_ANOMALY,
                        severity=RiskSeverity.LOW,
                        message="Block has no text content or candidates",
                    )
                )
                continue

            # 2. Low confidence candidate check
            low_conf_candidates = [
                c
                for c in block.candidates
                if c.confidence is not None and c.confidence < self._confidence_threshold
            ]
            if low_conf_candidates:
                issues.append(
                    ReviewIssue(
                        page_number=block.page_number,
                        block_id=block.block_id,
                        bbox=block.bbox,
                        issue_type=ReviewIssueType.LOW_CONFIDENCE,
                        severity=RiskSeverity.MEDIUM,
                        message=f"Candidate confidence below threshold ({self._confidence_threshold})",
                        candidates=low_conf_candidates,
                    )
                )

            # 3. Source / Formula disagreement check
            if len(block.candidates) > 1:
                distinct_values = {self._normalize_text(c.value) for c in block.candidates}
                if len(distinct_values) > 1:
                    issue_type = (
                        ReviewIssueType.FORMULA_CONFLICT
                        if block.block_type == BlockType.FORMULA
                        else ReviewIssueType.IDENTITY_CONFLICT
                    )
                    issues.append(
                        ReviewIssue(
                            page_number=block.page_number,
                            block_id=block.block_id,
                            bbox=block.bbox,
                            issue_type=issue_type,
                            severity=RiskSeverity.HIGH,
                            message="Multiple candidate sources produced conflicting values",
                            candidates=block.candidates,
                        )
                    )

            # 4. LaTeX syntax validation check
            latex_issues = self._check_latex_syntax(block)
            issues.extend(latex_issues)

        return issues

    def _normalize_text(self, text: str) -> str:
        """Normalize whitespace and basic symbols for comparing candidate values.

        Args:
            text: Raw candidate string value.

        Returns:
            Normalized string without whitespace for invariant comparison.
        """
        return re.sub(r"\s+", "", text).strip()

    def _check_latex_syntax(self, block: DocumentBlock) -> list[ReviewIssue]:
        """Validate syntax balance for formula blocks and LaTeX expressions.

        Args:
            block: Document block containing text and candidate representations.

        Returns:
            List of invalid LaTeX review issues if unbalanced tokens are detected.
        """
        issues: list[ReviewIssue] = []
        texts_to_check: list[str] = []

        if block.block_type == BlockType.FORMULA and block.text:
            texts_to_check.append(block.text)

        for candidate in block.candidates:
            if block.block_type == BlockType.FORMULA or "\\" in candidate.value:
                texts_to_check.append(candidate.value)

        for content in set(texts_to_check):
            if not self._is_latex_balanced(content):
                issues.append(
                    ReviewIssue(
                        page_number=block.page_number,
                        block_id=block.block_id,
                        bbox=block.bbox,
                        issue_type=ReviewIssueType.INVALID_LATEX,
                        severity=RiskSeverity.HIGH,
                        message=f"Unbalanced braces or invalid LaTeX syntax in expression: {content}",
                        candidates=block.candidates,
                    )
                )
                break

        return issues

    def _is_latex_balanced(self, text: str) -> bool:
        """Check if curly braces, brackets, parentheses, and math delimiters are balanced.

        Args:
            text: Mathematical expression or LaTeX text to check.

        Returns:
            True if all delimiters are properly paired and balanced, False otherwise.
        """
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

        if stack or (dollar_count % 2 != 0):
            return False

        return True

