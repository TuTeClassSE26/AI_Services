"""Provider-agnostic LLM structure resolver for exam import questions."""

import json
import logging
import re
from collections import defaultdict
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
    BlockType,
    CandidateSource,
    DocumentBlock,
    QuestionChoice,
    ReviewIssue,
    StructuredQuestion,
)
from app.services.exam_import.latex_postprocess import apply_latex_postprocess
from app.services.exam_import.question_merge import (
    is_incomplete_dung_sai_stem,
    merge_split_essay_questions,
    renumber_sequences,
)

logger = logging.getLogger(__name__)

_FORMULA_PLACEHOLDER_RE = re.compile(
    r"(:formula:|\[formula\])",
    re.IGNORECASE,
)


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

You also receive formula decision buckets from a deterministic rule engine:
- locked_formulas: LaTeX already decided — copy EXACTLY into stem/choices. Do NOT rewrite.
- needs_llm_formulas: conflicting/low-confidence candidates — pick azure/pix2tex/omml carefully using nearest_text; if it is a Vietnamese prose letter, treat as plain text; if latex starts with A/B/C/D as an MCQ label, put the label in choices and keep only the math value.
- not_formulas: Azure false positives (e.g. letter 'y' inside 'y tế'). Write as PLAIN TEXT, never wrap in $...$.

Azure/layout text may contain the placeholder :formula: or [formula]. Replace each with the matching locked latex, not_formula plain letter, or your chosen needs_llm value — one placeholder maps to one formula block in reading order.

Rules:
1. Identify Question Boundaries: Look for markers such as 'Câu 1:', 'Câu 2.', 'Question 1:', 'Bài 1:', etc. Each distinct marker number maps to exactly one StructuredQuestion. Set `sequence` to that number. Do not invent extra questions. Do not reset sequence numbering mid-document.
2. One object per "Câu N". PHẦN II (Đúng/Sai): keep the stem AND all items a) b) c) d) inside the SAME question object — never emit orphan a)/b)/c)/d) as a separate question.
3. Handle Multi-part & Page-Split Questions: Questions that span across multiple blocks or pages must be grouped into a single StructuredQuestion. If unfinished_from_previous_page is set, attach continuation (a)b)c)d) or remaining stem) to THAT question — do not invent a new sequence for orphan items.
4. Multiple Choice: Extract choices with labels 'A', 'B', 'C', 'D' (or 'A.', 'B.', etc.). Preserve LaTeX (e.g. \\frac{a}{b}, \\sqrt{x}).
5. Context & Images: If an image or table block belongs to a question stem or choice, include its block_id in `source_block_ids`.
6. For needs_llm_formulas only: candidates are alternatives. Prefer OMML, then Pix2Tex, then Azure when similar; never invent math from figures.
7. Traceability: Every question MUST track exact `source_block_ids` (UUIDs) from the input blocks. Never emit a question with empty or unknown source_block_ids.
8. Never leave `:formula:` or `[formula]` in stem/choice output.
9. Only extract questions present in this page/chunk's blocks; do not invent from other pages.
"""


class LLMStructureResolver:
    """Resolves exam document blocks into structured questions using an LLMClient.

    Primary path: GPT once per page with unfinished stem carry across pages.
    Within a page that exceeds ``max_blocks_per_batch``, uses overlapping windows.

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

        questions = await self._resolve_by_pages(blocks, issues)
        questions = merge_split_essay_questions(questions)
        questions = self._post_process_questions(questions, blocks)
        return renumber_sequences(questions)

    async def _resolve_by_pages(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
    ) -> list[StructuredQuestion]:
        """Run GPT once per page (or windowed within a large page), carry unfinished stems."""
        by_page: dict[int, list[DocumentBlock]] = defaultdict(list)
        for block in blocks:
            by_page[block.page_number].append(block)

        page_numbers = sorted(by_page.keys())
        logger.info(
            "Resolving structure by pages page_count=%s block_count=%s",
            len(page_numbers),
            len(blocks),
        )

        all_questions: list[StructuredQuestion] = []
        unfinished: str | None = None

        for page_no in page_numbers:
            page_blocks = by_page[page_no]
            page_block_ids = {b.block_id for b in page_blocks}
            page_issues = [i for i in issues if i.block_id in page_block_ids]

            if len(page_blocks) <= self._max_blocks_per_batch:
                page_questions = await self._resolve_chunk(
                    page_blocks,
                    page_issues,
                    unfinished_from_previous=unfinished,
                )
            else:
                logger.info(
                    "Page %s has %d blocks; windowing within page batch=%d overlap=%d",
                    page_no,
                    len(page_blocks),
                    self._max_blocks_per_batch,
                    self._batch_overlap,
                )
                page_questions = await self._resolve_windowed(
                    page_blocks,
                    page_issues,
                    unfinished_from_previous=unfinished,
                )

            all_questions.extend(page_questions)
            unfinished = None
            if page_questions and is_incomplete_dung_sai_stem(page_questions[-1].stem):
                unfinished = page_questions[-1].stem

        return all_questions

    async def _resolve_chunk(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
        *,
        unfinished_from_previous: str | None = None,
    ) -> list[StructuredQuestion]:
        """Resolve a single batch of document blocks."""
        prompt_payload = self._build_prompt_payload(
            blocks,
            issues,
            unfinished_from_previous=unfinished_from_previous,
        )

        user_prefix = (
            "Parse the following exam blocks and issues into structured questions:\n\n"
        )
        if unfinished_from_previous:
            user_prefix = (
                "IMPORTANT: unfinished_from_previous_page contains a stem from the prior "
                "page that ended mid-question. Merge continuation into one question with "
                "that stem; do not emit orphan items starting with only a).\n\n"
            ) + user_prefix

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"{user_prefix}{prompt_payload}",
            },
        ]

        logger.info(
            "Resolving chunk with LLMClient block_count=%d issue_count=%d model=%s "
            "has_unfinished=%s",
            len(blocks),
            len(issues),
            self._model_name or "default",
            bool(unfinished_from_previous),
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
        *,
        unfinished_from_previous: str | None = None,
    ) -> list[StructuredQuestion]:
        """Partition blocks into overlapping windows within one page."""
        all_questions: list[StructuredQuestion] = []
        unfinished = unfinished_from_previous

        step = max(1, self._max_blocks_per_batch - self._batch_overlap)
        block_count = len(blocks)

        for start_idx in range(0, block_count, step):
            end_idx = min(block_count, start_idx + self._max_blocks_per_batch)
            chunk_blocks = blocks[start_idx:end_idx]
            chunk_block_ids = {b.block_id for b in chunk_blocks}
            chunk_issues = [i for i in issues if i.block_id in chunk_block_ids]

            chunk_questions = await self._resolve_chunk(
                chunk_blocks,
                chunk_issues,
                unfinished_from_previous=unfinished,
            )

            for q in chunk_questions:
                if not self._is_duplicate_question(q, all_questions):
                    all_questions.append(q)

            unfinished = None
            if chunk_questions and is_incomplete_dung_sai_stem(chunk_questions[-1].stem):
                unfinished = chunk_questions[-1].stem

            if end_idx >= block_count:
                break

        return all_questions

    @classmethod
    def _post_process_questions(
        cls,
        questions: list[StructuredQuestion],
        blocks: list[DocumentBlock],
    ) -> list[StructuredQuestion]:
        """Drop hallucinations, dedupe near-duplicate sequences, fill formula placeholders."""
        known_ids = {b.block_id for b in blocks}
        blocks_by_id = {b.block_id: b for b in blocks}

        grounded: list[StructuredQuestion] = []
        for question in questions:
            valid_sources = [bid for bid in question.source_block_ids if bid in known_ids]
            if not valid_sources:
                logger.info(
                    "Dropping question without grounded source_block_ids sequence=%s",
                    question.sequence,
                )
                continue
            filled = cls._replace_formula_placeholders(
                question.model_copy(update={"source_block_ids": valid_sources}),
                blocks_by_id,
            )
            grounded.append(filled)

        deduped = cls._dedupe_by_sequence(grounded)
        filtered = cls._filter_by_text_markers(deduped, blocks, blocks_by_id)
        return apply_latex_postprocess(filtered, blocks)

    @classmethod
    def _filter_by_text_markers(
        cls,
        questions: list[StructuredQuestion],
        blocks: list[DocumentBlock],
        blocks_by_id: dict[UUID, DocumentBlock],
    ) -> list[StructuredQuestion]:
        """Drop formula-only invented questions when text-grounded ones exist.

        Marker membership is not used to hard-drop (OCR may miss ``Câu N`` on
        OLE-heavy DOCX); ``QuestionMarkerCountRule`` still warns in post-validate.
        """
        del blocks  # markers intentionally not used for hard filtering
        with_text = [
            q for q in questions if cls._has_text_source(q, blocks_by_id)
        ]
        if with_text and len(with_text) < len(questions):
            logger.info(
                "Filtered formula-only invented questions kept=%s dropped=%s",
                len(with_text),
                len(questions) - len(with_text),
            )
            return with_text
        return questions

    @staticmethod
    def _has_text_source(
        question: StructuredQuestion,
        blocks_by_id: dict[UUID, DocumentBlock],
    ) -> bool:
        for block_id in question.source_block_ids:
            block = blocks_by_id.get(block_id)
            if block is not None and block.block_type == BlockType.TEXT:
                return True
        return False

    @classmethod
    def _replace_formula_placeholders(
        cls,
        question: StructuredQuestion,
        blocks_by_id: dict[UUID, DocumentBlock],
    ) -> StructuredQuestion:
        hints = cls._formula_hints_for_question(question, blocks_by_id)
        hint_iter = iter(hints)

        def _next_hint(_match: re.Match[str]) -> str:
            try:
                return next(hint_iter)
            except StopIteration:
                return _match.group(0)

        def _fill(text: str) -> str:
            if not hints or not _FORMULA_PLACEHOLDER_RE.search(text):
                return text
            return _FORMULA_PLACEHOLDER_RE.sub(_next_hint, text)

        # Stem first, then choices — matches typical reading / placeholder order.
        filled_stem = _fill(question.stem)
        new_choices = [
            choice.model_copy(update={"content": _fill(choice.content)})
            for choice in question.choices
        ]
        return question.model_copy(
            update={"stem": filled_stem, "choices": new_choices}
        )

    @classmethod
    def _formula_hints_for_question(
        cls,
        question: StructuredQuestion,
        blocks_by_id: dict[UUID, DocumentBlock],
    ) -> list[str]:
        """Ordered replacement strings for successive :formula: placeholders."""
        hints: list[str] = []
        for block_id in question.source_block_ids:
            block = blocks_by_id.get(block_id)
            if block is None:
                continue
            formatted = cls._hint_from_block(block)
            if formatted:
                hints.append(formatted)
        if hints:
            return hints
        # Fallback: any preferred candidate on sourced blocks (legacy single-hint path)
        for block_id in question.source_block_ids:
            block = blocks_by_id.get(block_id)
            if block is None:
                continue
            raw = _preferred_formula_hint(block)
            if raw and not _FORMULA_PLACEHOLDER_RE.fullmatch(raw.strip()):
                hints.append(_format_math_hint(raw, plain=False))
        return hints

    @classmethod
    def _hint_from_block(cls, block: DocumentBlock) -> str | None:
        meta = block.metadata or {}
        decision = meta.get("formula_decision")
        chosen = (meta.get("chosen_latex") or "").strip()
        if decision == "not_formula" and chosen:
            return chosen
        if decision == "lock" and chosen and not _FORMULA_PLACEHOLDER_RE.fullmatch(chosen):
            return _format_math_hint(chosen, plain=False)
        if block.block_type != BlockType.FORMULA and not block.candidates:
            return None
        if decision in {"needs_llm", "review", None}:
            raw = chosen or _preferred_formula_hint(block)
            if raw and not _FORMULA_PLACEHOLDER_RE.fullmatch(raw.strip()):
                return _format_math_hint(raw, plain=False)
        return None

    @classmethod
    def _dedupe_by_sequence(
        cls,
        questions: list[StructuredQuestion],
    ) -> list[StructuredQuestion]:
        """Collapse near-duplicate questions that share sequence and content/sources."""
        kept: list[StructuredQuestion] = []
        for question in questions:
            replaced = False
            for index, existing in enumerate(kept):
                if not cls._should_collapse_sequence_pair(question, existing):
                    continue
                kept[index] = cls._prefer_question(existing, question)
                replaced = True
                break
            if not replaced:
                kept.append(question)
        return kept

    @classmethod
    def _should_collapse_sequence_pair(
        cls,
        left: StructuredQuestion,
        right: StructuredQuestion,
    ) -> bool:
        if left.sequence is None or right.sequence is None:
            return False
        if left.sequence != right.sequence:
            return False
        left_sources = set(left.source_block_ids)
        right_sources = set(right.source_block_ids)
        if left_sources and right_sources:
            shared = left_sources & right_sources
            overlap = len(shared) / min(len(left_sources), len(right_sources))
            if overlap >= 0.5:
                # Same sequence + shared sources: collapse near-duplicate over-splits.
                return cls._stems_near_duplicate(left.stem, right.stem)
        # Distinct source sets (e.g. Phần I / Phần II both "Câu 1"): keep both
        # unless stems are exactly the same after normalize.
        return cls._normalize_stem(left.stem) == cls._normalize_stem(right.stem)

    @classmethod
    def _stems_near_duplicate(cls, left: str, right: str) -> bool:
        left_n = cls._normalize_stem(left)
        right_n = cls._normalize_stem(right)
        if not left_n or not right_n:
            return False
        if left_n == right_n:
            return True
        return SequenceMatcher(None, left_n, right_n).ratio() >= 0.95

    @staticmethod
    def _prefer_question(
        first: StructuredQuestion,
        second: StructuredQuestion,
    ) -> StructuredQuestion:
        first_score = (len(first.source_block_ids), len(first.stem), len(first.choices))
        second_score = (
            len(second.source_block_ids),
            len(second.stem),
            len(second.choices),
        )
        return second if second_score > first_score else first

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
        *,
        unfinished_from_previous: str | None = None,
    ) -> str:
        compact_blocks: list[dict[str, Any]] = []
        locked_formulas: list[dict[str, Any]] = []
        needs_llm_formulas: list[dict[str, Any]] = []
        not_formulas: list[dict[str, Any]] = []

        for b in blocks:
            compact_blocks.append(
                {
                    "block_id": str(b.block_id),
                    "page": b.page_number,
                    "type": b.block_type.value,
                    "layout_text": b.text,
                    "preferred_hint": _preferred_formula_hint(b),
                    "formula_decision": (b.metadata or {}).get("formula_decision"),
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
            if b.block_type != BlockType.FORMULA:
                continue
            meta = b.metadata or {}
            decision = meta.get("formula_decision")
            nearest = meta.get("nearest_text") or ""
            if decision == "lock":
                locked_formulas.append(
                    {
                        "block_id": str(b.block_id),
                        "latex": meta.get("chosen_latex") or "",
                        "source": meta.get("chosen_source") or "none",
                    }
                )
            elif decision == "not_formula":
                not_formulas.append(
                    {
                        "block_id": str(b.block_id),
                        "plain_letter": meta.get("chosen_latex") or "",
                    }
                )
            elif decision in {"needs_llm", "review", None}:
                by_source: dict[str, str] = {}
                for candidate in b.candidates:
                    source = candidate.source
                    key = source.value if hasattr(source, "value") else str(source)
                    by_source.setdefault(key, candidate.value)
                needs_llm_formulas.append(
                    {
                        "block_id": str(b.block_id),
                        "azure": by_source.get("azure"),
                        "pix2tex": by_source.get("pix2tex"),
                        "omml": by_source.get("omml"),
                        "nearest_text": nearest,
                        "decision": decision or "needs_llm",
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

        payload: dict[str, Any] = {
            "document_blocks": compact_blocks,
            "locked_formulas": locked_formulas,
            "needs_llm_formulas": needs_llm_formulas,
            "not_formulas": not_formulas,
            "pre_validation_issues": compact_issues,
        }
        if unfinished_from_previous:
            payload["unfinished_from_previous_page"] = unfinished_from_previous

        return json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
        )


_PREFERRED_CANDIDATE_SOURCES = (
    CandidateSource.OMML,
    CandidateSource.PIX2TEX,
    CandidateSource.AZURE,
)


def _format_math_hint(raw: str, *, plain: bool) -> str:
    text = raw.strip()
    if plain or not text:
        return text
    if text.startswith("$") or text.startswith("\\("):
        return text
    return f"${text}$"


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
