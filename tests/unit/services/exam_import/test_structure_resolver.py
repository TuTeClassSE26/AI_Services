"""Unit tests for LLMStructureResolver and OpenAIStructureResolver."""

import json
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.clients.base_llm import LLMClient
from app.core.exceptions import PermanentJobError, RetryableJobError
from app.schemas.exam_imports import (
    BlockType,
    Candidate,
    DocumentBlock,
    QuestionChoice,
    StructuredQuestion,
)
from app.services.exam_import.llm_structure_resolver import (
    ExtractedChoice,
    ExtractedQuestionItem,
    ExtractedQuestionsResponse,
    LLMStructureResolver,
)
from app.services.exam_import.openai_structure_resolver import (
    OpenAIStructureResolver,
)
from openai.lib._pydantic import to_strict_json_schema


@pytest.fixture
def mock_llm_client() -> AsyncMock:
    return AsyncMock(spec=LLMClient)


@pytest.mark.asyncio
async def test_resolve_empty_blocks_returns_empty(mock_llm_client: AsyncMock) -> None:
    resolver = LLMStructureResolver(client=mock_llm_client)
    result = await resolver.resolve(blocks=[], issues=[])
    assert result == []
    mock_llm_client.create_structured_completion.assert_not_called()


@pytest.mark.asyncio
async def test_resolve_single_choice_question_success(
    mock_llm_client: AsyncMock,
) -> None:
    b1_id = uuid4()
    b2_id = uuid4()

    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Tính đạo hàm của hàm số y = x^2",
                    choices=[
                        QuestionChoice(
                            label="A", content="2x", source_block_ids=[b2_id]
                        ),
                        QuestionChoice(label="B", content="x", source_block_ids=[]),
                    ],
                    answer="A",
                    source_block_ids=[b1_id, b2_id],
                )
            ]
        )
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
            candidates=[
                Candidate(source="azure", value="A. 2x  B. x", confidence=0.95),
            ],
        ),
    ]

    resolver = LLMStructureResolver(client=mock_llm_client, model_name="gpt-4o")
    questions = await resolver.resolve(blocks=blocks, issues=[])

    assert len(questions) == 1
    q = questions[0]
    assert q.sequence == 1
    assert "Tính đạo hàm" in q.stem
    assert len(q.choices) == 2
    assert q.choices[0].label == "A"
    assert q.choices[0].content == "2x"
    assert q.answer is None
    assert b1_id in q.source_block_ids

    mock_llm_client.create_structured_completion.assert_called_once()
    messages = mock_llm_client.create_structured_completion.call_args.kwargs["messages"]
    assert "Answer extraction is disabled" in messages[1]["content"]
    assert "do not solve" in messages[0]["content"].lower() or "Do not solve" in messages[0]["content"]
    call_kwargs = mock_llm_client.create_structured_completion.call_args.kwargs
    assert call_kwargs["model"] == "gpt-4o"
    messages = call_kwargs["messages"]
    assert "candidates" in messages[1]["content"]
    assert "0.95" in messages[1]["content"]
    assert "Answer extraction is disabled" in messages[1]["content"]
    assert "Do not solve questions" in messages[0]["content"]
    assert "`$...$`" in messages[0]["content"]
    assert "[table:]" in messages[0]["content"]


@pytest.mark.asyncio
async def test_resolve_normalizes_tex_delimiters_and_markdown_image(
    mock_llm_client: AsyncMock,
) -> None:
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=2,
                    stem=r"Cho hàm số \(y=f(x)\). ![](fig_001.png)",
                    choices=[
                        ExtractedChoice(
                            label="A",
                            content=r"\(x=2\)",
                            source_block_ids=[],
                        )
                    ],
                    source_block_ids=[],
                )
            ]
        )
    )
    resolver = LLMStructureResolver(client=mock_llm_client)
    questions = await resolver.resolve(
        blocks=[
            DocumentBlock(page_number=1, block_type=BlockType.TEXT, text="Câu 2"),
        ],
        issues=[],
    )
    assert questions[0].stem == "Cho hàm số $y=f(x)$. ![](fig_001.png)"
    assert questions[0].image == "fig_001.png"
    assert questions[0].choices[0].content == "$x=2$"


@pytest.mark.asyncio
async def test_resolve_keeps_answer_when_extraction_enabled(
    mock_llm_client: AsyncMock,
) -> None:
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Tính đạo hàm",
                    choices=[],
                    answer="A",
                    source_block_ids=[],
                )
            ]
        )
    )
    resolver = LLMStructureResolver(
        client=mock_llm_client,
        allow_answer_extraction=True,
    )
    questions = await resolver.resolve(
        blocks=[
            DocumentBlock(page_number=1, block_type=BlockType.TEXT, text="Câu 1"),
        ],
        issues=[],
    )
    assert questions[0].answer == "A"


@pytest.mark.asyncio
async def test_prompt_payload_does_not_treat_first_candidate_as_content(
    mock_llm_client: AsyncMock,
) -> None:
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(questions=[])
    )
    azure_latex = r"x^2"
    pix2tex_latex = r"x^{2}+1"
    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.FORMULA,
        text=azure_latex,
        candidates=[
            Candidate(source="azure", value=azure_latex, confidence=0.4),
            Candidate(source="pix2tex", value=pix2tex_latex, confidence=None),
        ],
    )
    resolver = LLMStructureResolver(client=mock_llm_client)
    await resolver.resolve(blocks=[block], issues=[])

    payload = mock_llm_client.create_structured_completion.call_args.kwargs["messages"][
        1
    ]["content"]
    assert azure_latex in payload
    assert pix2tex_latex in payload
    assert (
        '"source": "azure"' in payload
        or '"source": "Azure"' in payload
        or "azure" in payload
    )
    assert "pix2tex" in payload
    assert "preferred_hint" in payload
    assert pix2tex_latex in payload
    parsed = json.loads(payload[payload.index("{") :])
    formula_block = parsed["document_blocks"][0]
    assert formula_block["layout_text"] == azure_latex
    assert formula_block["preferred_hint"] == pix2tex_latex
    candidate_values = {item["value"] for item in formula_block["candidates"]}
    assert candidate_values == {azure_latex, pix2tex_latex}


@pytest.mark.asyncio
async def test_resolve_backward_compatible_openai_resolver(
    mock_llm_client: AsyncMock,
) -> None:
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(questions=[])
    )
    resolver = OpenAIStructureResolver(client=mock_llm_client)
    res = await resolver.resolve(
        blocks=[
            DocumentBlock(page_number=1, block_type=BlockType.TEXT, text="Test"),
        ],
        issues=[],
    )
    assert res == []


@pytest.mark.asyncio
async def test_resolve_sliding_window_chunking_scaling(
    mock_llm_client: AsyncMock,
) -> None:
    # 6 blocks with max_blocks_per_batch=3 and overlap=1 -> 3 chunks
    blocks = [
        DocumentBlock(page_number=1, block_type=BlockType.TEXT, text=f"Block {i}")
        for i in range(6)
    ]

    mock_llm_client.create_structured_completion.side_effect = [
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Câu 1",
                    source_block_ids=[blocks[0].block_id],
                ),
                ExtractedQuestionItem(
                    sequence=2,
                    stem="Câu 2",
                    source_block_ids=[blocks[2].block_id],
                ),
            ]
        ),
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=2,
                    stem="Câu 2",
                    source_block_ids=[blocks[2].block_id],
                ),
                ExtractedQuestionItem(
                    sequence=3,
                    stem="Câu 3",
                    source_block_ids=[blocks[3].block_id],
                ),
            ]
        ),
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=4,
                    stem="Câu 4",
                    source_block_ids=[blocks[4].block_id],
                ),
            ]
        ),
    ]

    resolver = LLMStructureResolver(
        client=mock_llm_client,
        max_blocks_per_batch=3,
        batch_overlap=1,
    )

    questions = await resolver.resolve(blocks=blocks, issues=[])

    assert len(questions) == 4
    sequences = [q.sequence for q in questions]
    assert sequences == [1, 2, 3, 4]
    assert mock_llm_client.create_structured_completion.call_count == 3


@pytest.mark.asyncio
async def test_resolve_sliding_window_keeps_same_sequence_with_different_sources(
    mock_llm_client: AsyncMock,
) -> None:
    blocks = [
        DocumentBlock(page_number=1, block_type=BlockType.TEXT, text=f"Block {i}")
        for i in range(4)
    ]

    mock_llm_client.create_structured_completion.side_effect = [
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Phần I - Câu 1",
                    source_block_ids=[blocks[0].block_id],
                ),
            ]
        ),
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Phần II - Câu 1",
                    source_block_ids=[blocks[2].block_id],
                ),
            ]
        ),
    ]

    resolver = LLMStructureResolver(
        client=mock_llm_client,
        max_blocks_per_batch=2,
        batch_overlap=0,
    )

    questions = await resolver.resolve(blocks=blocks, issues=[])

    assert [q.stem for q in questions] == ["Phần I - Câu 1", "Phần II - Câu 1"]


@pytest.mark.asyncio
async def test_resolve_sliding_window_keeps_different_questions_with_shared_source(
    mock_llm_client: AsyncMock,
) -> None:
    blocks = [
        DocumentBlock(page_number=1, block_type=BlockType.TEXT, text=f"Block {i}")
        for i in range(4)
    ]

    mock_llm_client.create_structured_completion.side_effect = [
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Câu 1: Tính đạo hàm của hàm số y = x^2",
                    source_block_ids=[blocks[0].block_id, blocks[1].block_id],
                ),
            ]
        ),
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=2,
                    stem="Câu 2: Tìm nguyên hàm của hàm số y = 2x",
                    source_block_ids=[blocks[1].block_id, blocks[2].block_id],
                ),
            ]
        ),
        ExtractedQuestionsResponse(questions=[]),
    ]

    resolver = LLMStructureResolver(
        client=mock_llm_client,
        max_blocks_per_batch=2,
        batch_overlap=1,
    )

    questions = await resolver.resolve(blocks=blocks, issues=[])

    assert [q.sequence for q in questions] == [1, 2]


@pytest.mark.asyncio
async def test_resolve_provider_timeout_is_retryable(
    mock_llm_client: AsyncMock,
) -> None:
    mock_llm_client.create_structured_completion.side_effect = RetryableJobError(
        "LLM timeout"
    )

    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.TEXT,
        text="Câu 1: Câu hỏi mẫu",
    )

    resolver = LLMStructureResolver(client=mock_llm_client)

    with pytest.raises(RetryableJobError):
        await resolver.resolve(blocks=[block], issues=[])


@pytest.mark.asyncio
async def test_resolve_permanent_error_propagates(mock_llm_client: AsyncMock) -> None:
    mock_llm_client.create_structured_completion.side_effect = PermanentJobError(
        "API Key missing"
    )

    block = DocumentBlock(
        page_number=1,
        block_type=BlockType.TEXT,
        text="Câu 1: Câu hỏi mẫu",
    )

    resolver = LLMStructureResolver(client=mock_llm_client)

    with pytest.raises(PermanentJobError):
        await resolver.resolve(blocks=[block], issues=[])


@pytest.mark.asyncio
async def test_resolve_golden_fixture_blocks(mock_llm_client: AsyncMock) -> None:
    blocks_fixture_path = Path(
        "tests/fixtures/exam_import/expected/document_blocks.json"
    )
    expected_fixture_path = Path(
        "tests/fixtures/exam_import/expected/structured_questions.json"
    )

    with open(blocks_fixture_path, encoding="utf-8") as f:
        blocks_data = json.load(f)
    with open(expected_fixture_path, encoding="utf-8") as f:
        expected_data = json.load(f)

    blocks = [DocumentBlock.model_validate(item) for item in blocks_data]
    expected_questions = [
        StructuredQuestion.model_validate(item) for item in expected_data
    ]

    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(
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
    )

    resolver = LLMStructureResolver(client=mock_llm_client)
    resolved = await resolver.resolve(blocks=blocks, issues=[])

    assert len(resolved) == len(expected_questions)
    assert resolved[0].sequence == 1
    assert len(resolved[0].choices) == 4


def test_extracted_questions_schema_is_openai_strict_compatible() -> None:
    schema = to_strict_json_schema(ExtractedQuestionsResponse)
    forbidden = {"format", "minLength", "maxLength", "minimum", "maximum", "pattern"}
    found: set[str] = set()

    def _walk(node: object) -> None:
        if isinstance(node, dict):
            found.update(key for key in node if key in forbidden)
            for value in node.values():
                _walk(value)
        elif isinstance(node, list):
            for value in node:
                _walk(value)

    _walk(schema)
    assert not found, f"OpenAI-incompatible schema keywords: {sorted(found)}"
    properties = schema["$defs"]["ExtractedQuestionItem"]["properties"]
    assert "source_block_ids" in properties
    assert "sourceBlockIds" not in properties
