"""Unit tests for LLMStructureResolver and OpenAIStructureResolver."""

import json
import logging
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
    CutClassificationItem,
    CutClassificationResponse,
    ExtractedChoice,
    ExtractedQuestionItem,
    ExtractedQuestionsResponse,
    LLMStructureResolver,
    _message_text_content,
)
from app.services.exam_import.openai_structure_resolver import (
    OpenAIStructureResolver,
)
from openai.lib._pydantic import to_strict_json_schema


def _user_payload_json(content: object) -> dict:
    """Parse the JSON object appended after the no-solve / page prefix."""
    text = _message_text_content(content)
    start = text.find("{")
    assert start >= 0, text[:300]
    return json.loads(text[start:])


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
    assert (
        "do not solve" in messages[0]["content"].lower()
        or "Do not solve" in messages[0]["content"]
    )
    call_kwargs = mock_llm_client.create_structured_completion.call_args.kwargs
    assert call_kwargs["model"] == "gpt-4o"
    messages = call_kwargs["messages"]
    assert "Tính đạo hàm" in messages[1]["content"]
    assert "A. 2x" in messages[1]["content"]
    assert "Answer extraction is disabled" in messages[1]["content"]
    assert "Do not solve questions" in messages[0]["content"]
    assert "`$...$`" in messages[0]["content"]
    assert "[table:]" in messages[0]["content"]


@pytest.mark.asyncio
async def test_resolve_normalizes_tex_delimiters_and_markdown_image(
    mock_llm_client: AsyncMock,
) -> None:
    block_id = uuid4()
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
                    source_block_ids=[block_id],
                )
            ]
        )
    )
    resolver = LLMStructureResolver(client=mock_llm_client)
    questions = await resolver.resolve(
        blocks=[
            DocumentBlock(
                block_id=block_id,
                page_number=1,
                block_type=BlockType.TEXT,
                text="Câu 2",
            ),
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
    block_id = uuid4()
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Tính đạo hàm",
                    choices=[],
                    answer="A",
                    source_block_ids=[block_id],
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
            DocumentBlock(
                block_id=block_id,
                page_number=1,
                block_type=BlockType.TEXT,
                text="Câu 1",
            ),
        ],
        issues=[],
    )
    assert questions[0].answer == "A"


@pytest.mark.asyncio
async def test_prompt_payload_includes_formula_decision_buckets(
    mock_llm_client: AsyncMock,
) -> None:
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(questions=[])
    )
    locked = DocumentBlock(
        page_number=1,
        block_type=BlockType.FORMULA,
        text="x^2",
        candidates=[
            Candidate(source="azure", value="x^2", confidence=0.9),
            Candidate(source="pix2tex", value="x^{2}"),
        ],
        metadata={
            "formula_decision": "lock",
            "chosen_latex": "x^2",
            "chosen_source": "azure",
        },
    )
    conflict = DocumentBlock(
        page_number=1,
        block_type=BlockType.FORMULA,
        text=r"\frac{a}{b}",
        candidates=[
            Candidate(source="azure", value=r"\frac{a}{b}", confidence=0.7),
            Candidate(source="pix2tex", value=r"\frac{a}{6}"),
        ],
        metadata={
            "formula_decision": "needs_llm",
            "nearest_text": "Câu 3",
        },
    )
    prose = DocumentBlock(
        page_number=1,
        block_type=BlockType.FORMULA,
        text="y",
        candidates=[Candidate(source="azure", value="y", confidence=0.9)],
        metadata={"formula_decision": "not_formula", "chosen_latex": "y"},
    )
    resolver = LLMStructureResolver(client=mock_llm_client)
    await resolver.resolve(blocks=[locked, conflict, prose], issues=[])
    payload = mock_llm_client.create_structured_completion.call_args.kwargs["messages"][
        1
    ]["content"]
    parsed = _user_payload_json(payload)
    assert len(parsed["locked_formulas"]) == 1
    assert parsed["locked_formulas"][0]["latex"] == "x^2"
    assert len(parsed["needs_llm_formulas"]) == 1
    assert parsed["needs_llm_formulas"][0]["pix2tex"] == r"\frac{a}{6}"
    assert len(parsed["not_formulas"]) == 1
    assert parsed["not_formulas"][0]["plain_letter"] == "y"


@pytest.mark.asyncio
async def test_post_process_prefers_locked_chosen_latex(
    mock_llm_client: AsyncMock,
) -> None:
    text_id = uuid4()
    formula_id = uuid4()
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Tính :formula:",
                    source_block_ids=[text_id, formula_id],
                )
            ]
        )
    )
    blocks = [
        DocumentBlock(
            block_id=text_id,
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1",
        ),
        DocumentBlock(
            block_id=formula_id,
            page_number=1,
            block_type=BlockType.FORMULA,
            text="[formula]",
            candidates=[
                Candidate(source="pix2tex", value=r"x^{2}+1"),
                Candidate(source="azure", value="x^2", confidence=0.9),
            ],
            metadata={
                "formula_decision": "lock",
                "chosen_latex": "x^2",
                "chosen_source": "azure",
            },
        ),
    ]
    questions = await LLMStructureResolver(client=mock_llm_client).resolve(
        blocks=blocks, issues=[]
    )
    assert questions[0].stem == r"Tính $x^2$"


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
    # Prefer Azure over Pix when both are real LaTeX (Math-like needs_llm hints).
    assert formula_block["preferred_hint"] == azure_latex
    needs = parsed["needs_llm_formulas"][0]
    assert needs["azure"] == azure_latex
    assert needs["pix2tex"] == pix2tex_latex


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
async def test_resolve_carries_unfinished_mcq_to_next_page(
    mock_llm_client: AsyncMock,
) -> None:
    page1_id = uuid4()
    page2_id = uuid4()
    page1 = DocumentBlock(
        block_id=page1_id,
        page_number=2,
        block_type=BlockType.TEXT,
        text="Câu 9: Giá trị cực tiểu",
    )
    page2 = DocumentBlock(
        block_id=page2_id,
        page_number=3,
        block_type=BlockType.TEXT,
        text="B. 2  C. 3  D. 4",
    )
    mock_llm_client.create_structured_completion.side_effect = [
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=9,
                    stem="Câu 9: Giá trị cực tiểu",
                    choices=[
                        QuestionChoice(
                            label="A", content="1", source_block_ids=[page1_id]
                        )
                    ],
                    source_block_ids=[page1_id],
                )
            ]
        ),
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=9,
                    stem="B. 2",
                    choices=[
                        QuestionChoice(
                            label="B", content="2", source_block_ids=[page2_id]
                        ),
                        QuestionChoice(
                            label="C", content="3", source_block_ids=[page2_id]
                        ),
                        QuestionChoice(
                            label="D", content="4", source_block_ids=[page2_id]
                        ),
                    ],
                    source_block_ids=[page2_id],
                )
            ]
        ),
    ]
    resolver = LLMStructureResolver(
        client=mock_llm_client,
        max_blocks_per_batch=1,
    )
    questions = await resolver.resolve(blocks=[page1, page2], issues=[])
    assert len(questions) == 1
    assert [c.label for c in questions[0].choices] == ["A", "B", "C", "D"]
    second_payload = mock_llm_client.create_structured_completion.call_args_list[
        1
    ].kwargs["messages"][1]["content"]
    assert "unfinished_from_previous_page" in second_payload
    assert "missing_choice_labels" in second_payload


@pytest.mark.asyncio
async def test_post_process_drops_ungrounded_hallucinated_question(
    mock_llm_client: AsyncMock,
) -> None:
    real_id = uuid4()
    fake_id = uuid4()
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Câu 1 grounded",
                    source_block_ids=[real_id],
                ),
                ExtractedQuestionItem(
                    sequence=99,
                    stem="Câu ảo không có block",
                    source_block_ids=[fake_id],
                ),
                ExtractedQuestionItem(
                    sequence=100,
                    stem="Câu không source",
                    source_block_ids=[],
                ),
            ]
        )
    )
    blocks = [
        DocumentBlock(
            block_id=real_id,
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1 grounded",
        )
    ]
    resolver = LLMStructureResolver(client=mock_llm_client)
    questions = await resolver.resolve(blocks=blocks, issues=[])
    assert len(questions) == 1
    assert questions[0].sequence == 1


@pytest.mark.asyncio
async def test_post_process_dedupes_duplicate_sequence_over_split(
    mock_llm_client: AsyncMock,
) -> None:
    b1 = uuid4()
    b2 = uuid4()
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Câu 1. Tính đạo hàm",
                    source_block_ids=[b1],
                ),
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Câu 1. Tính đạo hàm",
                    choices=[
                        QuestionChoice(label="A", content="2x", source_block_ids=[b2])
                    ],
                    source_block_ids=[b1, b2],
                ),
            ]
        )
    )
    blocks = [
        DocumentBlock(
            block_id=b1, page_number=1, block_type=BlockType.TEXT, text="Câu 1"
        ),
        DocumentBlock(
            block_id=b2, page_number=1, block_type=BlockType.TEXT, text="A. 2x"
        ),
    ]
    resolver = LLMStructureResolver(client=mock_llm_client)
    questions = await resolver.resolve(blocks=blocks, issues=[])
    assert len(questions) == 1
    assert questions[0].sequence == 1
    assert len(questions[0].source_block_ids) == 2
    assert len(questions[0].choices) == 1


@pytest.mark.asyncio
async def test_post_process_fills_formula_placeholder_in_choice(
    mock_llm_client: AsyncMock,
) -> None:
    text_id = uuid4()
    formula_id = uuid4()
    latex = r"\overrightarrow{AG} = \frac{1}{3}\overrightarrow{AB} + \frac{1}{3}\overrightarrow{AC}"
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=3,
                    stem="Cho tứ diện ABCD có G là trọng tâm tam giác BCD.",
                    choices=[
                        QuestionChoice(
                            label="A",
                            content=":formula:",
                            source_block_ids=[formula_id],
                        ),
                    ],
                    source_block_ids=[text_id, formula_id],
                )
            ]
        )
    )
    blocks = [
        DocumentBlock(
            block_id=text_id,
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 3",
        ),
        DocumentBlock(
            block_id=formula_id,
            page_number=1,
            block_type=BlockType.FORMULA,
            text=":formula:",
            candidates=[
                Candidate(source="azure", value=latex, confidence=0.7),
                Candidate(source="pix2tex", value=latex, confidence=0.6),
            ],
            metadata={
                "formula_decision": "needs_llm",
                "chosen_latex": latex,
            },
        ),
    ]
    questions = await LLMStructureResolver(client=mock_llm_client).resolve(
        blocks=blocks, issues=[]
    )
    assert len(questions) == 1
    assert ":formula:" not in questions[0].choices[0].content
    assert "overrightarrow" in questions[0].choices[0].content


@pytest.mark.asyncio
async def test_post_process_replaces_formula_placeholders(
    mock_llm_client: AsyncMock,
) -> None:
    text_id = uuid4()
    formula_id = uuid4()
    latex = r"\frac{a}{b}"
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Tính :formula:",
                    choices=[
                        QuestionChoice(
                            label="A",
                            content="[formula]",
                            source_block_ids=[formula_id],
                        )
                    ],
                    source_block_ids=[text_id, formula_id],
                )
            ]
        )
    )
    blocks = [
        DocumentBlock(
            block_id=text_id,
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1. Tính",
        ),
        DocumentBlock(
            block_id=formula_id,
            page_number=1,
            block_type=BlockType.FORMULA,
            text="[formula]",
            candidates=[
                Candidate(source="pix2tex", value=latex),
                Candidate(source="azure", value="[formula]", confidence=0.2),
            ],
        ),
    ]
    resolver = LLMStructureResolver(client=mock_llm_client)
    questions = await resolver.resolve(blocks=blocks, issues=[])
    assert len(questions) == 1
    assert ":formula:" not in questions[0].stem
    assert latex in questions[0].stem
    # Single formula hint fills stem first; leftover choice placeholder is kept
    # for FormulaPlaceholderRule when GPT left a second marker.
    assert questions[0].choices[0].content == "[formula]"


@pytest.mark.asyncio
async def test_post_process_replaces_formula_placeholders_sequentially(
    mock_llm_client: AsyncMock,
) -> None:
    text_id = uuid4()
    formula_a = uuid4()
    formula_b = uuid4()
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Cho :formula: và :formula:",
                    source_block_ids=[text_id, formula_a, formula_b],
                )
            ]
        )
    )
    blocks = [
        DocumentBlock(
            block_id=text_id,
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1. Cho",
        ),
        DocumentBlock(
            block_id=formula_a,
            page_number=1,
            block_type=BlockType.FORMULA,
            text=":formula:",
            candidates=[Candidate(source="pix2tex", value="x^2")],
            metadata={
                "formula_decision": "lock",
                "chosen_latex": "x^2",
                "chosen_source": "pix2tex",
            },
        ),
        DocumentBlock(
            block_id=formula_b,
            page_number=1,
            block_type=BlockType.FORMULA,
            text=":formula:",
            candidates=[Candidate(source="pix2tex", value="y^2")],
            metadata={
                "formula_decision": "lock",
                "chosen_latex": "y^2",
                "chosen_source": "pix2tex",
            },
        ),
    ]
    resolver = LLMStructureResolver(client=mock_llm_client)
    questions = await resolver.resolve(blocks=blocks, issues=[])
    assert len(questions) == 1
    assert questions[0].stem == "Cho $x^2$ và $y^2$"


@pytest.mark.asyncio
async def test_single_page_skips_windowing_even_with_many_blocks(
    mock_llm_client: AsyncMock,
) -> None:
    blocks = [
        DocumentBlock(
            page_number=1,
            block_type=BlockType.TEXT,
            text=f"Câu {index}. filler text",
        )
        for index in range(60)
    ]
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(questions=[])
    )
    resolver = LLMStructureResolver(
        client=mock_llm_client,
        max_blocks_per_batch=50,
    )
    await resolver.resolve(blocks=blocks, issues=[])
    assert mock_llm_client.create_structured_completion.call_count == 1


@pytest.mark.asyncio
async def test_resolve_packs_consecutive_pages_into_one_gpt_request(
    mock_llm_client: AsyncMock,
) -> None:
    page1 = DocumentBlock(page_number=1, block_type=BlockType.TEXT, text="Câu 1")
    page2 = DocumentBlock(page_number=2, block_type=BlockType.TEXT, text="Câu 2")
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Câu 1 stem",
                    source_block_ids=[page1.block_id],
                ),
                ExtractedQuestionItem(
                    sequence=2,
                    stem="Câu 2 stem",
                    source_block_ids=[page2.block_id],
                ),
            ]
        )
    )
    resolver = LLMStructureResolver(client=mock_llm_client)
    questions = await resolver.resolve(blocks=[page1, page2], issues=[])
    assert mock_llm_client.create_structured_completion.call_count == 1
    assert [q.sequence for q in questions] == [1, 2]
    payload = mock_llm_client.create_structured_completion.call_args.kwargs["messages"][
        1
    ]["content"]
    parsed = _user_payload_json(payload)
    assert "unfinished_from_previous_page" not in parsed
    block_pages = {item["page"] for item in parsed["document_blocks"]}
    assert block_pages == {1, 2}


@pytest.mark.asyncio
async def test_resolve_does_not_pack_pages_over_block_cap(
    mock_llm_client: AsyncMock,
) -> None:
    page1 = [
        DocumentBlock(page_number=1, block_type=BlockType.TEXT, text=f"P1 {i}")
        for i in range(3)
    ]
    page2 = [
        DocumentBlock(page_number=2, block_type=BlockType.TEXT, text=f"P2 {i}")
        for i in range(3)
    ]
    mock_llm_client.create_structured_completion.side_effect = [
        ExtractedQuestionsResponse(questions=[]),
        ExtractedQuestionsResponse(questions=[]),
    ]
    resolver = LLMStructureResolver(
        client=mock_llm_client,
        max_blocks_per_batch=3,
    )
    await resolver.resolve(blocks=[*page1, *page2], issues=[])
    assert mock_llm_client.create_structured_completion.call_count == 2
    first_payload = _user_payload_json(
        mock_llm_client.create_structured_completion.call_args_list[0].kwargs[
            "messages"
        ][1]["content"]
    )
    second_payload = _user_payload_json(
        mock_llm_client.create_structured_completion.call_args_list[1].kwargs[
            "messages"
        ][1]["content"]
    )
    assert {item["page"] for item in first_payload["document_blocks"]} == {1}
    assert {item["page"] for item in second_payload["document_blocks"]} == {2}


@pytest.mark.asyncio
async def test_post_process_filters_formula_only_invented_questions(
    mock_llm_client: AsyncMock,
) -> None:
    text_id = uuid4()
    formula_id = uuid4()
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Câu 1. Tính đạo hàm",
                    source_block_ids=[text_id],
                ),
                ExtractedQuestionItem(
                    sequence=9,
                    stem="Câu 9: Tính giá trị của x",
                    source_block_ids=[formula_id],
                ),
            ]
        )
    )
    blocks = [
        DocumentBlock(
            block_id=text_id,
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1. Tính đạo hàm",
        ),
        DocumentBlock(
            block_id=formula_id,
            page_number=1,
            block_type=BlockType.FORMULA,
            text=r"x^2",
            candidates=[Candidate(source="pix2tex", value=r"x^2")],
        ),
    ]
    resolver = LLMStructureResolver(client=mock_llm_client)
    questions = await resolver.resolve(blocks=blocks, issues=[])
    assert len(questions) == 1
    assert questions[0].sequence == 1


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
    assert mock_llm_client.create_structured_completion.call_count == 1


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


@pytest.mark.asyncio
async def test_resolve_assigns_question_image_from_media_crops(
    mock_llm_client: AsyncMock,
) -> None:
    from app.schemas.exam_imports import BoundingBox
    from app.services.exam_import.media_crop import CroppedMedia

    text_id = uuid4()
    table_id = uuid4()
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Theo bảng sau:",
                    image="table_1.png",
                    source_block_ids=[text_id, table_id],
                )
            ]
        )
    )
    blocks = [
        DocumentBlock(
            block_id=text_id,
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1: Theo bảng sau:",
            bbox=BoundingBox(x=0.05, y=0.1, width=0.5, height=0.05),
        ),
        DocumentBlock(
            block_id=table_id,
            page_number=1,
            block_type=BlockType.TABLE,
            text="| a | b |",
            bbox=BoundingBox(x=0.05, y=0.2, width=0.6, height=0.2),
            metadata={"crop_filename": "table_1.png"},
        ),
    ]
    crops = [
        CroppedMedia(
            filename="table_1.png",
            kind="table",
            page_number=1,
            block_id=table_id,
            png_bytes=b"\x89PNG",
            nearest_text="Câu 1: Theo bảng sau:",
            y0=0.2,
        )
    ]

    questions = await LLMStructureResolver(client=mock_llm_client).resolve(
        blocks=blocks,
        issues=[],
        media_crops=crops,
    )

    assert len(questions) == 1
    assert questions[0].image == "table_1.png"

    payload = mock_llm_client.create_structured_completion.call_args.kwargs["messages"][
        1
    ]["content"]
    from app.services.exam_import.llm_structure_resolver import _message_text_content

    text = _message_text_content(payload)
    assert "images_metadata" in text
    assert "table_1.png" in text
    assert "suggested_image" in text
    assert isinstance(payload, str)
    assert "image_url" not in payload
    assert "data:image/png" not in payload


@pytest.mark.asyncio
async def test_resolve_drops_unknown_question_image(
    mock_llm_client: AsyncMock,
) -> None:
    text_id = uuid4()
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Câu 1",
                    image="fig_99.png",
                    source_block_ids=[text_id],
                )
            ]
        )
    )
    blocks = [
        DocumentBlock(
            block_id=text_id,
            page_number=1,
            block_type=BlockType.TEXT,
            text="Câu 1",
        )
    ]

    questions = await LLMStructureResolver(client=mock_llm_client).resolve(
        blocks=blocks,
        issues=[],
        media_crops=[],
    )

    assert questions[0].image is None


def test_iter_page_batches_does_not_split_on_image_count() -> None:
    from app.services.exam_import.llm_structure_resolver import iter_page_batches
    from app.services.exam_import.media_crop import CroppedMedia

    by_page = {
        page: [
            DocumentBlock(
                page_number=page,
                block_type=BlockType.TEXT,
                text=f"Câu {page}",
            )
        ]
        for page in (1, 2, 3)
    }
    crops_by_page = {
        page: [
            CroppedMedia(
                filename=f"fig_{page}_{index}.png",
                kind="figure",
                page_number=page,
                block_id=by_page[page][0].block_id,
                png_bytes=b"png",
            )
            for index in range(5)
        ]
        for page in (1, 2, 3)
    }
    batches = iter_page_batches(
        [1, 2, 3],
        by_page,
        crops_by_page,
        max_blocks=50,
    )
    assert len(batches) == 1
    assert [block.page_number for block in batches[0][0]] == [1, 2, 3]
    assert len(batches[0][1]) == 15


@pytest.mark.asyncio
async def test_resolve_logs_token_totals_across_requests(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from app.clients.openai_client import TokenUsage

    class _TrackingClient:
        def __init__(self) -> None:
            self.last_usage = TokenUsage()

        async def create_structured_completion(
            self, **kwargs: object
        ) -> ExtractedQuestionsResponse:
            self.last_usage = TokenUsage(
                input_tokens=2_000,
                output_tokens=200,
                cached_tokens=1_500,
            )
            return ExtractedQuestionsResponse(questions=[])

    client = _TrackingClient()
    blocks = [
        DocumentBlock(page_number=1, block_type=BlockType.TEXT, text="Câu 1"),
        DocumentBlock(page_number=2, block_type=BlockType.TEXT, text="Câu 2"),
    ]
    resolver = LLMStructureResolver(
        client=client,
        model_name="gpt-5-mini",
        max_blocks_per_batch=1,
    )
    with caplog.at_level(logging.INFO):
        await resolver.resolve(blocks=blocks, issues=[])
    assert "GPT structure resolve TOTAL requests=2" in caplog.text
    assert "input_tokens=4000" in caplog.text
    assert "output_tokens=400" in caplog.text
    assert "cached_tokens=3000" in caplog.text
    assert "estimated_cost_usd=" in caplog.text


@pytest.mark.asyncio
async def test_oversized_page_is_windowed_at_default_batch_size(
    mock_llm_client: AsyncMock,
) -> None:
    page1 = DocumentBlock(page_number=1, block_type=BlockType.TEXT, text="Câu 1")
    page3 = [
        DocumentBlock(page_number=3, block_type=BlockType.TEXT, text=f"Block {index}")
        for index in range(48)
    ]
    mock_llm_client.create_structured_completion.side_effect = [
        ExtractedQuestionsResponse(questions=[]),
        ExtractedQuestionsResponse(questions=[]),
        ExtractedQuestionsResponse(questions=[]),
    ]
    await LLMStructureResolver(client=mock_llm_client).resolve(
        blocks=[page1, *page3],
        issues=[],
    )
    assert mock_llm_client.create_structured_completion.call_count == 3


@pytest.mark.asyncio
async def test_checkpoint_skips_gpt_on_retry(mock_llm_client: AsyncMock) -> None:
    from app.services.exam_import.gpt_batch_checkpoint import InMemoryGptBatchCheckpoint

    job_id = uuid4()
    block = DocumentBlock(page_number=1, block_type=BlockType.TEXT, text="Câu 1")
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(
            questions=[
                ExtractedQuestionItem(
                    sequence=1,
                    stem="Câu 1 stem",
                    source_block_ids=[block.block_id],
                )
            ]
        )
    )
    checkpoint = InMemoryGptBatchCheckpoint()
    resolver = LLMStructureResolver(
        client=mock_llm_client,
        checkpoint=checkpoint,
    )
    first = await resolver.resolve(blocks=[block], issues=[], job_id=job_id)
    second = await resolver.resolve(blocks=[block], issues=[], job_id=job_id)
    assert mock_llm_client.create_structured_completion.call_count == 1
    assert first[0].stem == second[0].stem == "Câu 1 stem"


@pytest.mark.asyncio
async def test_low_confidence_issues_are_not_sent_to_gpt(
    mock_llm_client: AsyncMock,
) -> None:
    from app.schemas.exam_imports import ReviewIssue, ReviewIssueType, RiskSeverity

    block = DocumentBlock(page_number=1, block_type=BlockType.TEXT, text="Câu 1")
    mock_llm_client.create_structured_completion.return_value = (
        ExtractedQuestionsResponse(questions=[])
    )
    issues = [
        ReviewIssue(
            page_number=1,
            block_id=block.block_id,
            issue_type=ReviewIssueType.LOW_CONFIDENCE,
            severity=RiskSeverity.MEDIUM,
            message="low ocr",
        ),
        ReviewIssue(
            page_number=1,
            block_id=block.block_id,
            issue_type=ReviewIssueType.FORMULA_CONFLICT,
            severity=RiskSeverity.HIGH,
            message="azure vs pix",
        ),
    ]
    await LLMStructureResolver(client=mock_llm_client).resolve(
        blocks=[block], issues=issues
    )
    payload = _user_payload_json(
        mock_llm_client.create_structured_completion.call_args.kwargs["messages"][1][
            "content"
        ]
    )
    assert payload["pre_validation_issues"] == []


@pytest.mark.asyncio
async def test_classify_cut_questions_keeps_parser_stem(
    mock_llm_client: AsyncMock,
) -> None:
    original = StructuredQuestion(
        sequence=7,
        stem="Câu 7. Phát biểu nào sau đây đúng?",
        question_type="essay",
        choices=[],
        source_block_ids=[],
        metadata={"ambiguous": True, "ambiguous_reasons": ["unknown_structure"]},
    )
    mock_llm_client.create_structured_completion.return_value = (
        CutClassificationResponse(
            questions=[
                CutClassificationItem(
                    sequence=7,
                    question_type="mcq",
                    choices=[
                        ExtractedChoice(label="A", content="Đúng"),
                        ExtractedChoice(label="B", content="Sai"),
                    ],
                )
            ]
        )
    )
    resolver = LLMStructureResolver(client=mock_llm_client)
    classified = await resolver.classify_cut_questions([original])
    assert classified[0].stem == original.stem
    assert classified[0].question_type == "mcq"
    assert [choice.label for choice in classified[0].choices] == ["A", "B"]
    payload = mock_llm_client.create_structured_completion.call_args.kwargs["messages"][
        1
    ]["content"]
    assert "already-cut" in payload
    assert "document_blocks" not in payload
    assert "needs_llm_formulas" not in payload
