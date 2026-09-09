"""Unit tests for HybridStructureResolver GPT-on-ambiguity behavior."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.schemas.exam_imports import BlockType, Candidate, DocumentBlock, StructuredQuestion
from app.services.exam_import.hybrid_structure_resolver import HybridStructureResolver
from app.services.exam_import.llm_structure_resolver import LLMStructureResolver


def _mcq_blocks() -> list[DocumentBlock]:
    return [
        DocumentBlock(
            block_id=uuid4(),
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1. Cho hàm số y = f(x). Giá trị cực đại bằng:",
            candidates=[Candidate(source="mathpix", value="Câu 1", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="A. 1",
            candidates=[Candidate(source="mathpix", value="A. 1", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="B. 2",
            candidates=[Candidate(source="mathpix", value="B. 2", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="C. 3",
            candidates=[Candidate(source="mathpix", value="C. 3", confidence=0.95)],
        ),
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="D. 4",
            candidates=[Candidate(source="mathpix", value="D. 4", confidence=0.95)],
        ),
    ]


@pytest.mark.asyncio
async def test_hybrid_skips_gpt_when_parser_is_certain() -> None:
    llm = AsyncMock(spec=LLMStructureResolver)
    resolver = HybridStructureResolver(llm_resolver=llm)
    questions = await resolver.resolve(_mcq_blocks(), [])
    assert len(questions) == 1
    llm.resolve.assert_not_called()


@pytest.mark.asyncio
async def test_hybrid_calls_gpt_only_for_ambiguous_blocks() -> None:
    llm = AsyncMock(spec=LLMStructureResolver)
    llm.resolve.return_value = [
        StructuredQuestion(sequence=1, stem="Ambiguous stem", choices=[], source_block_ids=[])
    ]
    blocks = [
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text="Không có marker câu hỏi, chỉ đoạn văn.",
            candidates=[Candidate(source="mathpix", value="text", confidence=0.4)],
        )
    ]
    resolver = HybridStructureResolver(llm_resolver=llm)
    questions = await resolver.resolve(blocks, [])
    llm.resolve.assert_awaited()
    assert questions
