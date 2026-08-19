"""Unit tests for OpenAIStructureResolver."""

import json
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from app.clients.openai_client import OpenAIClient
from app.core.exceptions import JobValidationError, PermanentJobError, RetryableJobError
from app.schemas.exam_imports import (
    BlockType,
    Candidate,
    DocumentBlock,
    QuestionChoice,
    ReviewIssue,
    ReviewIssueType,
    RiskSeverity,
    StructuredQuestion,
)
from app.services.exam_import.openai_structure_resolver import (
    ExtractedQuestionItem,
    ExtractedQuestionsResponse,
    OpenAIStructureResolver,
)


@pytest.fixture
def mock_openai_client() -> AsyncMock:
    return AsyncMock(spec=OpenAIClient)


@pytest.mark.asyncio
async def test_resolve_empty_blocks_returns_empty(mock_openai_client: AsyncMock) -> None:
    resolver = OpenAIStructureResolver(client=mock_openai_client)
    result = await resolver.resolve(blocks=[], issues=[])
    assert result == []
    mock_openai_client.create_structured_completion.assert_not_called()


@pytest.mark.asyncio
async def test_resolve_single_choice_question_success(mock_openai_client: AsyncMock) -> None:
    b1_id = uuid4()
    b2_id = uuid4()

    mock_openai_client.create_structured_completion.return_value = ExtractedQuestionsResponse(
        questions=[
            ExtractedQuestionItem(
                sequence=1,
                stem="Tính đạo hàm của hàm số y = x^2",
                choices=[
                    QuestionChoice(label="A", content="2x", source_block_ids=[b2_id]),
                    QuestionChoice(label="B", content="x", source_block_ids=[]),
                ],
                answer="A",
                source_block_ids=[b1_id, b2_id],
            )
        ]
    )

    blocks = [
        DocumentBlock(
            block_id=b1_id,
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1: Tính đạo hàm của hàm số y = x^2",
        ),
        DocumentBlock(
            block_id=b2_id,
            page_number=1,
            block_type=BlockType.TEXT,
            text="A. 2x  B. x",
        ),
    ]

    resolver = OpenAIStructureResolver(client=mock_openai_client)
    questions = await resolver.resolve(blocks=blocks, issues=[])

    assert len(questions) == 1
    q = questions[0]
    assert q.sequence == 1
    assert "Tính đạo hàm" in q.stem
    assert len(q.choices) == 2
    assert q.choices[0].label == "A"
    assert q.choices[0].content == "2x"
    assert q.answer == "A"
    assert b1_id in q.source_block_ids


@pytest.mark.asyncio
async def test_resolve_provider_timeout_is_retryable(mock_openai_client: AsyncMock) -> None:
    mock_openai_client.create_structured_completion.side_effect = RetryableJobError("OpenAI timeout")

    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.TEXT,
        text="Câu 1: Câu hỏi mẫu",
    )

    resolver = OpenAIStructureResolver(client=mock_openai_client)

    with pytest.raises(RetryableJobError):
        await resolver.resolve(blocks=[block], issues=[])


@pytest.mark.asyncio
async def test_resolve_permanent_error_propagates(mock_openai_client: AsyncMock) -> None:
    mock_openai_client.create_structured_completion.side_effect = PermanentJobError("API Key missing")

    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.TEXT,
        text="Câu 1: Câu hỏi mẫu",
    )

    resolver = OpenAIStructureResolver(client=mock_openai_client)

    with pytest.raises(PermanentJobError):
        await resolver.resolve(blocks=[block], issues=[])


@pytest.mark.asyncio
async def test_resolve_golden_fixture_blocks(mock_openai_client: AsyncMock) -> None:
    blocks_fixture_path = Path("tests/fixtures/exam_import/expected/document_blocks.json")
    expected_fixture_path = Path("tests/fixtures/exam_import/expected/structured_questions.json")

    with open(blocks_fixture_path, encoding="utf-8") as f:
        blocks_data = json.load(f)
    with open(expected_fixture_path, encoding="utf-8") as f:
        expected_data = json.load(f)

    blocks = [DocumentBlock.model_validate(item) for item in blocks_data]
    expected_questions = [StructuredQuestion.model_validate(item) for item in expected_data]

    mock_openai_client.create_structured_completion.return_value = ExtractedQuestionsResponse(
        questions=[
            ExtractedQuestionItem(
                sequence=q.sequence,
                stem=q.stem,
                choices=q.choices,
                answer=q.answer,
                source_block_ids=q.source_block_ids,
            )
            for q in expected_questions
        ]
    )

    resolver = OpenAIStructureResolver(client=mock_openai_client)
    resolved = await resolver.resolve(blocks=blocks, issues=[])

    assert len(resolved) == len(expected_questions)
    assert resolved[0].sequence == 1
    assert len(resolved[0].choices) == 4
