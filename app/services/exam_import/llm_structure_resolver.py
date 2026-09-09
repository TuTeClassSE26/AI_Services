"""Provider-agnostic LLM structure resolver for exam import questions."""

import json
import logging
from difflib import SequenceMatcher
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.clients.base_llm import LLMClient
from app.core.exceptions import (
    ExternalServiceError,
    JobValidationError,
    PermanentJobError,
    RetryableJobError,
)
from app.schemas.exam_imports import (
    CandidateSource,
    DocumentBlock,
    QuestionChoice,
    ReviewIssue,
    StructuredQuestion,
)
from app.services.exam_import.markdown_math import (
    first_markdown_image_filename,
    normalize_math_delimiters_outside_tables,
)

logger = logging.getLogger(__name__)


class _LlmStructuredModel(BaseModel):
    """OpenAI structured-output models must avoid UUID format and minLength."""

    model_config = ConfigDict(extra="forbid")


class ExtractedChoice(_LlmStructuredModel):
    """Choice extracted by the LLM; IDs stay strings until post-parse."""

    label: str = Field(description="Choice label such as A, B, C, or D.")
    content: str = Field(description="Choice text, including inline LaTeX.")
    source_block_ids: list[str] = Field(
        default_factory=list,
        description="Document block IDs that contributed to this choice.",
    )

    @field_validator("source_block_ids", mode="before")
    @classmethod
    def _stringify_block_ids(cls, value: Any) -> list[str]:
        if not value:
            return []
        return [str(item) for item in value]


class ExtractedQuestionItem(_LlmStructuredModel):
    """Internal model for structured question extraction from LLM."""

    sequence: int | None = Field(
        default=None,
        description="The sequence/number of the question if present (e.g., 1 for 'Câu 1')",
    )
    stem: str = Field(
        description="The main question text or statement, including any math/tables inline.",
    )
    choices: list[ExtractedChoice] = Field(
        default_factory=list,
        description="List of multiple-choice options (label like 'A', 'B' and content).",
    )
    answer: str | None = Field(
        default=None,
        description=(
            "Always null. Do not solve the question or invent an answer key. "
            "Only copy a printed answer-key label when the caller explicitly "
            "enables answer extraction."
        ),
    )
    source_block_ids: list[str] = Field(
        default_factory=list,
        description="Document block IDs that contributed to this question.",
    )

    @field_validator("source_block_ids", mode="before")
    @classmethod
    def _stringify_block_ids(cls, value: Any) -> list[str]:
        if not value:
            return []
        return [str(item) for item in value]

    @field_validator("choices", mode="before")
    @classmethod
    def _coerce_choices(cls, value: Any) -> Any:
        if not value:
            return []
        coerced: list[Any] = []
        for item in value:
            if isinstance(item, QuestionChoice):
                coerced.append(
                    {
                        "label": item.label,
                        "content": item.content,
                        "source_block_ids": [
                            str(block_id) for block_id in item.source_block_ids
                        ],
                    }
                )
            else:
                coerced.append(item)
        return coerced


class ExtractedQuestionsResponse(_LlmStructuredModel):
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
3. Multiple Choice: Extract choices with labels 'A', 'B', 'C', 'D' (or 'A.', 'B.', etc.). LaTeX `\\begin{itemize}...\\item[A.]...\\end{itemize}` is a choice list — put those items in `choices`, never leave A–D in the stem. A later page that continues with `\\item[C.]` / `\\item[D.]` (no new `Câu N`) belongs to the open question. Preserve math delimiters `$...$` / `$$...$$` / `\\(...\\)` / `\\[...\\]`, LaTeX `tabular`, `<smiles>…</smiles>`, and `![](filename)` for figures. Never rewrite `$y=f(x)$` as `(y=f(x))`. Never convert LaTeX `tabular` or replace tables or images with `[table:]` or `[image:]` placeholders.
4. Context & Images: If an image or table block belongs to a question stem or choice, include its block_id in `source_block_ids` and keep the markdown table or `![](filename)` in the stem/content.
5. Candidates are alternatives, not ranked answers: never treat the first list item or `preferred_hint` as ground truth. Use review issues and compare every candidate. When one LaTeX value is required, prefer Mathpix, then OMML, then Pix2Tex, then Azure.
6. Traceability: Every question and choice MUST track the exact `source_block_ids` (UUIDs) from which it was constructed.
7. Do not solve questions. Do not compute, infer, or invent answer keys. Do not OCR a PDF or detect bounding boxes. Set `answer` to null unless answer-key extraction is enabled and the document text itself contains an explicit answer table for that question.
"""

_NO_SOLVE_PROMPT = (
    "Answer extraction is disabled. You must set every question's `answer` field to null. "
    "Do not solve, grade, or guess keys."
)
_ALLOW_KEY_PROMPT = (
    "Answer extraction is enabled. Copy an answer only when the document text "
    "contains an explicit answer key or answer table for that question. Never compute it."
)


class LLMStructureResolver:
    """Resolves exam document blocks into structured questions using an LLMClient.

    Supports chunking & sliding window partitioning for long documents (> max_blocks_per_batch).

    Implements the ``StructureResolver`` protocol from ``app.services.exam_import_stages``.

    Args:
        client: Configured ``LLMClient`` instance.
        model_name: Optional override for the LLM model name.
        max_blocks_per_batch: Maximum blocks per batch sent to LLM.
        batch_overlap: Number of overlapping blocks between adjacent batches.
        allow_answer_extraction: When False, strip ``answer`` after parse.
    """

    def __init__(
        self,
        client: LLMClient,
        model_name: str | None = None,
        max_blocks_per_batch: int = 50,
        batch_overlap: int = 3,
        allow_answer_extraction: bool = False,
    ) -> None:
        self._client = client
        self._model_name = model_name
        self._max_blocks_per_batch = max_blocks_per_batch
        self._batch_overlap = max(0, batch_overlap)
        self._allow_answer_extraction = allow_answer_extraction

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
        policy = (
            _ALLOW_KEY_PROMPT if self._allow_answer_extraction else _NO_SOLVE_PROMPT
        )

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"{policy}\n\n"
                    "Parse the following exam blocks and issues into structured questions:"
                    f"\n\n{prompt_payload}"
                ),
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

        return [_to_structured_question(q, self._allow_answer_extraction) for q in response.questions]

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
    CandidateSource.MATHPIX,
    CandidateSource.OMML,
    CandidateSource.PIX2TEX,
    CandidateSource.AZURE,
)


def _to_structured_question(
    item: ExtractedQuestionItem,
    allow_answer_extraction: bool,
) -> StructuredQuestion:
    """Convert LLM output into the domain question contract."""
    stem = (
        normalize_math_delimiters_outside_tables(item.stem.strip()) or "(empty stem)"
    )
    return StructuredQuestion(
        sequence=item.sequence if item.sequence and item.sequence >= 1 else None,
        stem=stem,
        choices=_to_question_choices(item.choices),
        answer=item.answer if allow_answer_extraction else None,
        image=first_markdown_image_filename(stem),
        source_block_ids=_to_uuids(item.source_block_ids),
    )


def _to_question_choices(items: list[ExtractedChoice]) -> list[QuestionChoice]:
    choices: list[QuestionChoice] = []
    for item in items:
        label = item.label.strip()
        content = normalize_math_delimiters_outside_tables(item.content.strip())
        if not label or not content:
            continue
        choices.append(
            QuestionChoice(
                label=label,
                content=content,
                source_block_ids=_to_uuids(item.source_block_ids),
            )
        )
    return choices


def _to_uuids(values: list[str]) -> list[UUID]:
    parsed: list[UUID] = []
    for raw in values:
        try:
            parsed.append(UUID(str(raw)))
        except (ValueError, TypeError):
            logger.warning("Ignoring invalid source_block_id from LLM")
    return parsed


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
