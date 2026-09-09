"""Structure resolver: deterministic parser first, GPT only for ambiguous cases."""

from __future__ import annotations

import logging
from uuid import UUID

from app.schemas.exam_imports import DocumentBlock, ReviewIssue, StructuredQuestion
from app.services.exam_import.llm_structure_resolver import LLMStructureResolver
from app.services.exam_import.question_parser import DeterministicQuestionParser

logger = logging.getLogger(__name__)


class HybridStructureResolver:
    """Run the deterministic parser, then GPT on the uncertain remainder only.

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
        media_crops: list[object] | None = None,
    ) -> list[StructuredQuestion]:
        if not blocks:
            return []

        parsed = self._parser.parse(blocks)
        if not parsed.questions:
            logger.info("Deterministic parser found no questions; falling back to GPT")
            return await self._resolve_with_llm(blocks, issues, media_crops)

        if not parsed.ambiguous_questions and not parsed.unassigned_block_ids:
            logger.info(
                "Deterministic parser resolved questions=%s without GPT",
                len(parsed.certain_questions),
            )
            return list(parsed.certain_questions)

        llm_blocks = _blocks_for_llm(
            blocks,
            parsed.ambiguous_questions,
            parsed.unassigned_block_ids,
        )
        logger.info(
            "Deterministic parser certain=%s ambiguous=%s unassigned_blocks=%s "
            "gpt_blocks=%s",
            len(parsed.certain_questions),
            len(parsed.ambiguous_questions),
            len(parsed.unassigned_block_ids),
            len(llm_blocks),
        )
        llm_questions = await self._resolve_with_llm(llm_blocks, issues, media_crops)
        return _merge_questions(parsed.certain_questions, llm_questions)

    async def _resolve_with_llm(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
        media_crops: list[object] | None = None,
    ) -> list[StructuredQuestion]:
        if self._llm_resolver is None:
            return []
        if not blocks:
            return []
        return await self._llm_resolver.resolve(
            blocks, issues, media_crops=media_crops
        )


def _blocks_for_llm(
    blocks: list[DocumentBlock],
    ambiguous_questions: tuple[StructuredQuestion, ...],
    unassigned_block_ids: tuple[UUID, ...],
) -> list[DocumentBlock]:
    wanted = set(unassigned_block_ids)
    for question in ambiguous_questions:
        wanted.update(question.source_block_ids)
        for choice in question.choices:
            wanted.update(choice.source_block_ids)
    if not wanted:
        return list(blocks)
    return [block for block in blocks if block.block_id in wanted]


def _merge_questions(
    certain: tuple[StructuredQuestion, ...],
    llm_questions: list[StructuredQuestion],
) -> list[StructuredQuestion]:
    merged = list(certain)
    certain_sequences = {
        question.sequence for question in certain if question.sequence is not None
    }
    certain_stems = {_normalize(question.stem) for question in certain}
    for question in llm_questions:
        if question.sequence is not None and question.sequence in certain_sequences:
            continue
        if _normalize(question.stem) in certain_stems:
            continue
        merged.append(question)
    merged.sort(key=lambda item: (item.sequence is None, item.sequence or 0))
    return merged


def _normalize(stem: str) -> str:
    return " ".join(stem.casefold().split())
