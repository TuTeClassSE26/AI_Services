"""Provider-agnostic LLM structure resolver for exam import questions."""

import json
import logging
from typing import Any
from uuid import UUID

from pydantic import Field

from app.clients.base_llm import LLMClient
from app.core.exceptions import (
    ExternalServiceError,
    JobValidationError,
    PermanentJobError,
    RetryableJobError,
)
from app.schemas.common import APIModel
from app.schemas.exam_imports import (
    DocumentBlock,
    QuestionChoice,
    ReviewIssue,
    StructuredQuestion,
)

logger = logging.getLogger(__name__)


class ExtractedQuestionItem(APIModel):
    """Internal model for structured question extraction from LLM."""

    sequence: int | None = Field(
        default=None,
        description="The sequence/number of the question if present (e.g., 1 for 'Câu 1')",
    )
    stem: str = Field(
        description="The main question text or statement, including any math/tables inline.",
    )
    choices: list[QuestionChoice] = Field(
        default_factory=list,
        description="List of multiple-choice options (label like 'A', 'B' and content).",
    )
    answer: str | None = Field(
        default=None,
        description="The correct answer key or explanation if indicated in the text.",
    )
    source_block_ids: list[UUID] = Field(
        default_factory=list,
        description="List of UUIDs of document blocks that contributed to this question.",
    )


class ExtractedQuestionsResponse(APIModel):
    """Envelope model for strict structured LLM output."""

    questions: list[ExtractedQuestionItem] = Field(
        default_factory=list,
        description="List of questions resolved from the input blocks.",
    )


SYSTEM_PROMPT = """You are an expert exam structure parser for high school and university tests in Vietnam.
Your task is to analyze a sequence of document blocks (which may contain text, mathematical formulas in LaTeX, tables, or image references) and resolve them into well-formed structured exam questions.

Rules:
1. Identify Question Boundaries: Look for markers such as 'Câu 1:', 'Câu 2.', 'Question 1:', 'Bài 1:', etc.
2. Handle Multi-part & Page-Split Questions: Questions that span across multiple blocks or pages must be grouped into a single StructuredQuestion.
3. Multiple Choice: Extract choices with labels 'A', 'B', 'C', 'D' (or 'A.', 'B.', etc.). The content must preserve LaTeX math formatting (e.g. \\frac{a}{b}, \\sqrt{x}).
4. Context & Images: If an image or table block belongs to a question stem or choice, include its block_id in `source_block_ids` and reference it in the stem/content.
5. Review Issues Context: Use provided pre-validation issues (e.g. formula conflicts, low confidence) and candidate metadata (source and confidence) to select the most coherent representation.
6. Traceability: Every question and choice MUST track the exact `source_block_ids` (UUIDs) from which it was constructed.
"""


class LLMStructureResolver:
    """Resolves exam document blocks into structured questions using an LLMClient.

    Implements the ``StructureResolver`` protocol from ``app.services.exam_import_stages``.

    Args:
        client: Configured ``LLMClient`` instance.
        model_name: Optional override for the LLM model name.
    """

    def __init__(self, client: LLMClient, model_name: str | None = None) -> None:
        self._client = client
        self._model_name = model_name

    async def resolve(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
    ) -> list[StructuredQuestion]:
        """Resolve document blocks and pre-validation issues into structured questions.

        Args:
            blocks: Normalized document blocks from the normalizer stage.
            issues: Pre-validation review issues from the rule risk evaluator stage.

        Returns:
            List of structured questions with stem, choices, answer, and source block IDs.

        Raises:
            PermanentJobError: If the document blocks cannot be processed or configuration is invalid.
            RetryableJobError: If the LLM provider encounters transient errors (timeout, rate limit).
            JobValidationError: If LLM output fails schema validation.
        """
        if not blocks:
            logger.info(
                "No document blocks provided to structure resolver; returning empty list"
            )
            return []

        prompt_payload = self._build_prompt_payload(blocks, issues)

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Parse the following exam blocks and issues into structured questions:\n\n{prompt_payload}",
            },
        ]

        logger.info(
            "Resolving question structure with LLMClient block_count=%d issue_count=%d model=%s",
            len(blocks),
            len(issues),
            self._model_name or "default",
        )

        try:
            response: ExtractedQuestionsResponse = (
                await self._client.create_structured_completion(
                    messages=messages,
                    response_model=ExtractedQuestionsResponse,
                    model=self._model_name,
                    temperature=0.0,
                )
            )
        except (PermanentJobError, RetryableJobError, JobValidationError):
            raise
        except ExternalServiceError as exc:
            logger.warning(
                "External service error during structure resolution: %s", exc
            )
            raise RetryableJobError(f"LLM external service failure: {exc}") from exc
        except (TypeError, KeyError, AttributeError, ValueError) as exc:
            # Code / mapping bug: raise as PermanentJobError to avoid infinite retry loops
            logger.exception(
                "Programming or mapping error during structure resolution: %s", exc
            )
            raise PermanentJobError(
                f"Fatal processing error in structure resolver: {exc}"
            ) from exc

        return [
            StructuredQuestion(
                sequence=q.sequence,
                stem=q.stem,
                choices=q.choices,
                answer=q.answer,
                source_block_ids=q.source_block_ids,
            )
            for q in response.questions
        ]

    def _build_prompt_payload(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
    ) -> str:
        """Construct a lightweight, structured text payload of blocks and issues.

        Preserves candidate metadata (source, confidence) to aid LLM disambiguation.

        Args:
            blocks: List of document blocks.
            issues: List of review issues.

        Returns:
            JSON-formatted string representation for the LLM prompt.
        """
        compact_blocks: list[dict[str, Any]] = []
        for b in blocks:
            best_val = b.text or (b.candidates[0].value if b.candidates else "")
            compact_blocks.append(
                {
                    "block_id": str(b.block_id),
                    "page": b.page_number,
                    "type": b.block_type.value,
                    "content": best_val,
                    "candidates": [
                        {
                            "source": c.source,
                            "value": c.value,
                            "confidence": round(c.confidence, 4)
                            if c.confidence is not None
                            else None,
                        }
                        for c in b.candidates
                    ],
                }
            )

        compact_issues: list[dict[str, Any]] = [
            {
                "block_id": str(i.block_id) if i.block_id else None,
                "page": i.page_number,
                "type": i.issue_type.value,
                "severity": i.severity.value,
                "message": i.message,
            }
            for i in issues
        ]

        return json.dumps(
            {
                "document_blocks": compact_blocks,
                "pre_validation_issues": compact_issues,
            },
            ensure_ascii=False,
            indent=2,
        )
