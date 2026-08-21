"""Default post-validator implementation for the exam import pipeline."""

import logging
from collections.abc import Sequence

from app.schemas.exam_imports import DocumentBlock, ReviewIssue, StructuredQuestion
from app.services.exam_import.post_validation_rules import (
    PostValidationRule,
    get_default_post_validation_rules,
)

logger = logging.getLogger(__name__)


class DefaultPostValidator:
    """Post-validator executing deterministic validation rules after structure resolution.

    Implements the ``PostValidator`` protocol from ``app.services.exam_import_stages``.

    Args:
        rules: Sequence of post-validation rules to run. Defaults to standard rule set.
    """

    def __init__(
        self,
        rules: Sequence[PostValidationRule] | None = None,
    ) -> None:
        self._rules = (
            tuple(rules) if rules is not None else get_default_post_validation_rules()
        )

    async def validate(
        self,
        blocks: list[DocumentBlock],
        questions: list[StructuredQuestion],
    ) -> list[ReviewIssue]:
        """Validate questions against document blocks and return detected review issues.

        Args:
            blocks: Normalized document blocks.
            questions: Resolved structured questions from structure resolver.

        Returns:
            List of detected ReviewIssue items.
        """
        all_issues: list[ReviewIssue] = []

        logger.info(
            "Executing post-validation with %d rules on %d questions and %d blocks",
            len(self._rules),
            len(questions),
            len(blocks),
        )

        for rule in self._rules:
            try:
                rule_issues = rule.validate(blocks, questions)
                all_issues.extend(rule_issues)
            except Exception as exc:
                logger.exception(
                    "Error executing post-validation rule %s: %s",
                    type(rule).__name__,
                    exc,
                )
                raise

        logger.info(
            "Post-validation completed, generated %d review issues", len(all_issues)
        )
        return all_issues
