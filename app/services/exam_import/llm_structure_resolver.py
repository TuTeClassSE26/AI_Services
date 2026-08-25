"""Provider-agnostic LLM structure resolver for exam import questions."""

import json
import logging
from difflib import SequenceMatcher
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
    CandidateSource,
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
5. Candidates are alternatives, not ranked answers: never treat the first list item or `preferred_hint` as ground truth. Use review issues and compare every candidate. When one LaTeX value is required, prefer OMML, then Pix2Tex, then Azure.
6. Traceability: Every question and choice MUST track the exact `source_block_ids` (UUIDs) from which it was constructed.
"""


class LLMStructureResolver:
    """Resolves exam document blocks into structured questions using an LLMClient.

    Supports chunking & sliding window partitioning for long documents (> max_blocks_per_batch).

    Implements the ``StructureResolver`` protocol from ``app.services.exam_import_stages``.

    Args:
        client: Configured ``LLMClient`` instance.
        model_name: Optional override for the LLM model name.
        max_blocks_per_batch: Maximum blocks per batch sent to LLM.
        batch_overlap: Number of overlapping blocks between adjacent batches.
    """

    def __init__(
        self,
        client: LLMClient,
        model_name: str | None = None,
        max_blocks_per_batch: int = 50,
        batch_overlap: int = 3,
    ) -> None:
        self._client = client
        self._model_name = model_name
        self._max_blocks_per_batch = max_blocks_per_batch
        self._batch_overlap = max(0, batch_overlap)

    async def resolve(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
    ) -> list[StructuredQuestion]:
        """Resolve document blocks and pre-validation issues into structured questions."""
        if not blocks:
            logger.info(
                "No document blocks provided to structure resolver; returning empty list"
            )
            return []

        # If document is within single batch limit, resolve directly
        if len(blocks) <= self._max_blocks_per_batch:
            return await self._resolve_chunk(blocks, issues)

        # Scaled processing: Sliding window chunking across document blocks
        logger.info(
            "Document has %d blocks; partitioning into batches of %d with %d overlap",
            len(blocks),
            self._max_blocks_per_batch,
            self._batch_overlap,
        )
        return await self._resolve_windowed(blocks, issues)

    async def _resolve_chunk(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
    ) -> list[StructuredQuestion]:
        """Resolve a single batch of document blocks."""
        prompt_payload = self._build_prompt_payload(blocks, issues)

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Parse the following exam blocks and issues into structured questions:\n\n{prompt_payload}",
            },
        ]

        logger.info(
            "Resolving chunk with LLMClient block_count=%d issue_count=%d model=%s",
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

    async def _resolve_windowed(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
    ) -> list[StructuredQuestion]:
        """Partition blocks into overlapping windows, resolve, and deduplicate questions."""
        all_questions: list[StructuredQuestion] = []

        step = max(1, self._max_blocks_per_batch - self._batch_overlap)
        block_count = len(blocks)

        for start_idx in range(0, block_count, step):
            end_idx = min(block_count, start_idx + self._max_blocks_per_batch)
            chunk_blocks = blocks[start_idx:end_idx]
            chunk_block_ids = {b.block_id for b in chunk_blocks}
            chunk_issues = [i for i in issues if i.block_id in chunk_block_ids]

            chunk_questions = await self._resolve_chunk(chunk_blocks, chunk_issues)

            for q in chunk_questions:
                if not self._is_duplicate_question(q, all_questions):
                    all_questions.append(q)

            if end_idx >= block_count:
                break

        return all_questions

    @staticmethod
    def _is_duplicate_question(
        candidate: StructuredQuestion,
        existing_questions: list[StructuredQuestion],
    ) -> bool:
        """Return true only for likely sliding-window duplicates."""
        candidate_stem = LLMStructureResolver._normalize_stem(candidate.stem)
        candidate_sources = set(candidate.source_block_ids)

        for existing in existing_questions:
            existing_sources = set(existing.source_block_ids)
            existing_stem = LLMStructureResolver._normalize_stem(existing.stem)

            if not candidate_sources or not existing_sources:
                continue

            shared_sources = candidate_sources & existing_sources
            if not shared_sources:
                continue

            source_overlap = len(shared_sources) / min(
                len(candidate_sources),
                len(existing_sources),
            )
            stems_match = candidate_stem and (
                candidate_stem == existing_stem
                or SequenceMatcher(None, candidate_stem, existing_stem).ratio() >= 0.86
            )

            if source_overlap >= 0.5 and stems_match:
                return True

        return False

    @staticmethod
    def _normalize_stem(stem: str) -> str:
        """Normalize stem text enough to identify repeated overlap output."""
        return " ".join(stem.casefold().split())

    def _build_prompt_payload(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
    ) -> str:
        compact_blocks: list[dict[str, Any]] = []
        for b in blocks:
            compact_blocks.append(
                {
                    "block_id": str(b.block_id),
                    "page": b.page_number,
                    "type": b.block_type.value,
                    "layout_text": b.text,
                    "preferred_hint": _preferred_formula_hint(b),
                    "candidates": [
                        {
                            "source": c.source,
                            "value": c.value,
                            "confidence": (
                                round(c.confidence, 4)
                                if c.confidence is not None
                                else None
                            ),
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


_PREFERRED_CANDIDATE_SOURCES = (
    CandidateSource.OMML,
    CandidateSource.PIX2TEX,
    CandidateSource.AZURE,
)


def _preferred_formula_hint(block: DocumentBlock) -> str | None:
    """Layout-independent hint; not a ground-truth formula value."""
    values_by_source: dict[CandidateSource, str] = {}
    for candidate in block.candidates:
        source = candidate.source
        if isinstance(source, str):
            try:
                source = CandidateSource(source)
            except ValueError:
                continue
        values_by_source.setdefault(source, candidate.value)
    for source in _PREFERRED_CANDIDATE_SOURCES:
        value = values_by_source.get(source)
        if value:
            return value
    if block.text:
        return block.text
    return None
