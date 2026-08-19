"""Rule-based risk evaluator for exam import document blocks."""

from collections.abc import Sequence

from app.schemas.exam_imports import (
    DocumentBlock,
    ReviewIssue,
)
from app.services.exam_import.risk_rules import (
    RiskRule,
    get_default_risk_rules,
)


class RuleBasedRiskEvaluator:
    """Evaluates risks on normalized document blocks using pluggable deterministic rules.

    Implements the ``RiskEvaluator`` protocol from ``app.services.exam_import_stages``.
    Detects empty/anomalous blocks, low confidence OCR/extraction candidates,
    disagreements between multi-source candidates, and unbalanced LaTeX syntax.

    Args:
        confidence_threshold: Minimum confidence score (0.0 to 1.0) below which
            a candidate is flagged as low confidence. Defaults to 0.75.
        rules: Optional custom sequence of ``RiskRule`` strategies. If None,
            the default set of risk rules is used.
    """

    def __init__(
        self,
        confidence_threshold: float = 0.75,
        rules: Sequence[RiskRule] | None = None,
    ) -> None:
        self._confidence_threshold = confidence_threshold
        self._rules = (
            tuple(rules)
            if rules is not None
            else get_default_risk_rules(confidence_threshold=confidence_threshold)
        )

    async def evaluate(self, blocks: list[DocumentBlock]) -> list[ReviewIssue]:
        """Evaluate deterministic risks on normalized document blocks across all rules.

        Args:
            blocks: List of normalized document blocks to inspect.

        Returns:
            List of detected review issues, preserving block positions and candidates.
        """
        issues: list[ReviewIssue] = []

        for block in blocks:
            for rule in self._rules:
                rule_issues = rule.evaluate_block(block)
                issues.extend(rule_issues)
                # If block is an anomaly, skip secondary rules for this block
                if any(i.issue_type.value == "structureAnomaly" for i in rule_issues):
                    break

        return issues
