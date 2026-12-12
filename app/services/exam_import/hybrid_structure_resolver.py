"""Structure resolver: deterministic parser first, GPT only for unknown cuts."""

from __future__ import annotations

import logging
import re
from uuid import UUID

from app.schemas.exam_imports import (
    BlockType,
    DocumentBlock,
    ReviewIssue,
    StructuredQuestion,
)
from app.services.exam_import.llm_structure_resolver import LLMStructureResolver
from app.services.exam_import.media_crop import CroppedMedia
from app.services.exam_import.question_merge import (
    question_section_label,
    sort_questions_by_source_order,
)
from app.services.exam_import.question_parser import (
    DeterministicQuestionParser,
    is_exam_chrome_stem,
)
from app.services.exam_import.section_scores import apply_section_scores
from app.services.exam_import.sqrt_repair import repair_question_roots

logger = logging.getLogger(__name__)

_MISSED_QUESTION_RE = re.compile(r"(?i)^(Câu|Bài|Question)\s+\d+")
_STRUCTURE_REASONS = frozenset({"unknown_structure"})


class HybridStructureResolver:
    """Keep parser cuts. GPT classifies unknown questions; full extract only if parser finds none.

    Implements ``StructureResolver``. GPT never receives a PDF or page image.
    """

    def __init__(
        self,
        parser: DeterministicQuestionParser | None = None,
        llm_resolver: LLMStructureResolver | None = None,
    ) -> None:
        self._parser = parser or DeterministicQuestionParser()
        self._llm_resolver = llm_resolver

    async def resolve(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
        media_crops: list[CroppedMedia] | None = None,
        job_id: UUID | None = None,
    ) -> list[StructuredQuestion]:
        """Resolve the document structure from available extraction evidence."""
        if not blocks:
            return []

        parsed = self._parser.parse(blocks)
        if not parsed.questions:
            logger.info("Deterministic parser found no questions; falling back to GPT")
            return _finish(
                await self._resolve_with_llm(blocks, issues, media_crops, job_id),
                blocks,
            )

        unknown = tuple(
            question
            for question in parsed.ambiguous_questions
            if _needs_structure_classify(question)
            and not is_exam_chrome_stem(question.stem)
        )
        kept_ambiguous = tuple(
            question
            for question in parsed.ambiguous_questions
            if not _needs_structure_classify(question)
        )
        missed_blocks = _missed_question_blocks(blocks, parsed.unassigned_block_ids)

        logger.info(
            "Deterministic parser certain=%s unknown_structure=%s "
            "kept_ambiguous=%s unassigned_blocks=%s missed_question_blocks=%s",
            len(parsed.certain_questions),
            len(unknown),
            len(kept_ambiguous),
            len(parsed.unassigned_block_ids),
            len(missed_blocks),
        )

        classified = list(unknown)
        if unknown:
            classified = await self._classify_unknown(unknown, job_id)

        classified_iter = iter(classified)
        unknown_ids = {question.question_id for question in unknown}
        kept: list[StructuredQuestion] = []
        for question in parsed.questions:
            if is_exam_chrome_stem(question.stem):
                continue
            if question.question_id in unknown_ids:
                classified_question = next(classified_iter, question)
                if not is_exam_chrome_stem(classified_question.stem):
                    kept.append(classified_question)
            else:
                kept.append(question)

        if missed_blocks:
            extra = await self._resolve_with_llm(
                missed_blocks, issues, media_crops, job_id
            )
            kept = _merge_questions(tuple(kept), extra, blocks)
        return _finish(kept, blocks)

    async def _classify_unknown(
        self,
        questions: tuple[StructuredQuestion, ...],
        job_id: UUID | None,
    ) -> list[StructuredQuestion]:
        if self._llm_resolver is None:
            return list(questions)
        classified = await self._llm_resolver.classify_cut_questions(
            list(questions),
            job_id=job_id,
        )
        if not classified:
            return list(questions)
        return classified

    async def _resolve_with_llm(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
        media_crops: list[CroppedMedia] | None = None,
        job_id: UUID | None = None,
    ) -> list[StructuredQuestion]:
        if self._llm_resolver is None:
            return []
        if not blocks:
            return []
        return await self._llm_resolver.resolve(
            blocks, issues, media_crops=media_crops, job_id=job_id
        )


def _needs_structure_classify(question: StructuredQuestion) -> bool:
    reasons = (question.metadata or {}).get("ambiguous_reasons") or []
    return any(reason in _STRUCTURE_REASONS for reason in reasons)


def _missed_question_blocks(
    blocks: list[DocumentBlock],
    unassigned_block_ids: tuple[UUID, ...],
) -> list[DocumentBlock]:
    """Leftover Câu/Bài/Question markers only — not leftover figures or formulas."""
    wanted = set(unassigned_block_ids)
    if not wanted:
        return []
    marker_pages = {
        block.page_number
        for block in blocks
        if block.block_id in wanted
        and block.block_type == BlockType.TEXT
        and _MISSED_QUESTION_RE.match((block.text or "").strip())
    }
    if not marker_pages:
        return []
    return [
        block
        for block in blocks
        if block.block_id in wanted and block.page_number in marker_pages
    ]


def _merge_questions(
    certain: tuple[StructuredQuestion, ...],
    llm_questions: list[StructuredQuestion],
    blocks: list[DocumentBlock],
) -> list[StructuredQuestion]:
    merged = list(certain)
    certain_keys = {
        (question_section_label(question), question.sequence)
        for question in certain
        if question.sequence is not None
    }
    certain_stems = {_normalize(question.stem) for question in certain}
    for question in llm_questions:
        identity = (
            question_section_label(question),
            question.sequence,
        )
        if question.sequence is not None and identity in certain_keys:
            continue
        if _normalize(question.stem) in certain_stems:
            continue
        merged.append(question)
    return sort_questions_by_source_order(merged, blocks)


def _normalize(stem: str) -> str:
    return " ".join(stem.casefold().split())


def _finish(
    questions: list[StructuredQuestion], blocks: list[DocumentBlock]
) -> list[StructuredQuestion]:
    """Order, clean up OCR roots and fill section points on the final question list."""
    ordered = sort_questions_by_source_order(questions, blocks)
    return apply_section_scores(repair_question_roots(ordered), blocks)
