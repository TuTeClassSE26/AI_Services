"""Unit tests for RubricGeneratorService RAG similarity threshold bypass logic."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from app.schemas.chunk import ChunkPayload, SemanticCheckpoint
from app.services.essay_grading.retrieval_service import RetrievalResultItem
from app.services.essay_grading.rubric_generator import (
    LLMRubricSynthesisOutput,
    RubricGeneratorService,
    validate_generated_rubric_math,
)


@pytest.fixture
def mock_retrieval_service():
    service = MagicMock()
    service.retrieve_reference_rubrics = AsyncMock()
    return service


@pytest.fixture
def mock_llm_client():
    client = MagicMock()
    client.create_structured_completion = AsyncMock()
    return client


@pytest.fixture
def sample_match_item():
    payload = ChunkPayload(
        doc_id="doc_101",
        chunk_type="PARENT_DOC",
        subject="Toán",
        grade=10,
        topic="Phương trình",
        raw_problem="Giải phương trình 2x + 4 = 0",
        core_concept="Phương trình bậc nhất một ẩn",
        final_answer="x = -2",
        method_id="M01",
        method_name="Phương pháp đại số SGK",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1, name="Chuyển vế", expected_outcome="2x = -4"
            ),
            SemanticCheckpoint(
                step_order=2, name="Chia 2 vế", expected_outcome="x = -2"
            ),
        ],
    )
    return RetrievalResultItem(
        chunk_id="chunk_101",
        doc_id="doc_101",
        chunk_type="PARENT_DOC",
        final_score=0.82,  # Similarity score 0.82 >= 0.80 threshold
        vector_score=0.85,
        lexical_score=0.80,
        metadata_score=1.0,
        payload=payload,
        raw_content="Giải phương trình 2x + 4 = 0",
    )


@pytest.mark.asyncio
async def test_rubric_generator_bypasses_llm_when_similarity_above_threshold(
    mock_retrieval_service,
    mock_llm_client,
    sample_match_item,
):
    """When RAG score (0.82) >= threshold (0.80), LLM call is bypassed and seeded rubric is returned directly."""
    mock_retrieval_service.retrieve_reference_rubrics.return_value = [sample_match_item]

    service = RubricGeneratorService(
        retrieval_service=mock_retrieval_service,
        llm_client=mock_llm_client,
    )

    result = await service.generate_rubric_for_question(
        raw_problem="Giải phương trình 2x + 4 = 0",
        question_id="q_test_01",
        subject="Toán",
        grade=10,
    )

    assert result.question_id == "q_test_01"
    assert result.matched_chunk_id == "chunk_101"
    assert result.similarity_score == 0.82
    assert result.core_concept == "Phương trình bậc nhất một ẩn"
    assert result.final_answer == "x = -2"
    assert len(result.solution_method.checkpoints) == 2
    mock_llm_client.create_structured_completion.assert_not_awaited()


@pytest.mark.asyncio
async def test_rubric_generator_calls_llm_when_similarity_below_threshold(
    mock_retrieval_service,
    mock_llm_client,
    sample_match_item,
):
    """When RAG score (0.75) < threshold (0.80), LLM synthesis is invoked."""
    sample_match_item.final_score = 0.75
    mock_retrieval_service.retrieve_reference_rubrics.return_value = [sample_match_item]
    mock_llm_client.create_structured_completion.return_value = (
        LLMRubricSynthesisOutput(
            core_concept="Phương trình bậc nhất",
            final_answer="x = -2",
            strategy_steps=["Chuyển vế và chia"],
            method_name="Phương pháp đại số SGK",
            checkpoints=[
                SemanticCheckpoint(
                    step_order=1, name="Chuyển vế", expected_outcome="2x = -4"
                ),
                SemanticCheckpoint(
                    step_order=2, name="Chia 2 vế", expected_outcome="x = -2"
                ),
            ],
            common_pitfalls=["Nhầm dấu khi chuyển vế"],
        )
    )

    service = RubricGeneratorService(
        retrieval_service=mock_retrieval_service,
        llm_client=mock_llm_client,
    )

    result = await service.generate_rubric_for_question(
        raw_problem="Giải phương trình 2x + 4 = 0",
        question_id="q_test_02",
        subject="Toán",
        grade=10,
    )

    assert result.question_id == "q_test_02"
    assert result.similarity_score == 0.75
    assert result.matched_chunk_id == "chunk_101"
    mock_llm_client.create_structured_completion.assert_awaited_once()


@pytest.mark.asyncio
async def test_low_similarity_chunk_is_not_sent_to_the_rubric_prompt(
    mock_retrieval_service,
    mock_llm_client,
    sample_match_item,
):
    sample_match_item.final_score = 0.41
    sample_match_item.payload.core_concept = "Miền nghiệm hệ bất phương trình"
    mock_retrieval_service.retrieve_reference_rubrics.return_value = [sample_match_item]
    mock_llm_client.create_structured_completion.return_value = (
        LLMRubricSynthesisOutput(
            core_concept="Định lí sin",
            final_answer="AC",
            strategy_steps=["Tính góc"],
            method_name="Giải tam giác",
            checkpoints=[
                SemanticCheckpoint(step_order=1, name="Góc", expected_outcome="49 độ")
            ],
        )
    )
    service = RubricGeneratorService(mock_retrieval_service, mock_llm_client)
    result = await service.generate_rubric_for_question(
        raw_problem="Tính độ rộng con sông.",
        question_id="q_low",
        subject="Toán",
        grade=10,
    )
    messages = mock_llm_client.create_structured_completion.call_args.kwargs["messages"]
    prompt = messages[1]["content"]
    assert "ĐỘ TƯƠNG ĐỒNG THẤP" not in prompt
    assert "Miền nghiệm" not in prompt
    assert result.matched_chunk_id is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "field", ["raw_solution", "current_rubric", "teacher_feedback"]
)
async def test_teacher_input_disables_high_similarity_bypass_and_reaches_prompt(
    mock_retrieval_service, mock_llm_client, sample_match_item, field
):
    mock_retrieval_service.retrieve_reference_rubrics.return_value = [sample_match_item]
    mock_llm_client.create_structured_completion.return_value = (
        LLMRubricSynthesisOutput(
            core_concept="Equation",
            final_answer="x = -2",
            strategy_steps=[],
            method_name="Teacher method",
            common_pitfalls=[],
            checkpoints=[
                SemanticCheckpoint(
                    step_order=1, name="Solve", expected_outcome="x = -2"
                )
            ],
        )
    )
    marker = "TEACHER_REFERENCE_MARKER"
    value = {"finalAnswer": marker} if field == "current_rubric" else marker
    service = RubricGeneratorService(mock_retrieval_service, mock_llm_client)
    await service.generate_rubric_for_question(
        raw_problem="2x + 4 = 0", **{field: value}
    )
    mock_llm_client.create_structured_completion.assert_awaited_once()
    messages = mock_llm_client.create_structured_completion.call_args.kwargs["messages"]
    assert marker in messages[1]["content"]
    assert "ưu tiên dùng lời giải đó" in messages[0]["content"]


def test_sanitize_latex_text_repairs_json_control_chars_and_missing_backslashes():
    from app.services.essay_grading.rubric_generator import sanitize_latex_text

    # Case 1: \r (0x0D) followed by ightarrow -> \rightarrow, \f (0x0C) followed by rac -> \frac
    corrupted_vector = "\rightarrow{OA} = \frac{-1}{2} \rightarrow{AC}"  # \r and \f in standard string are control chars
    repaired = sanitize_latex_text(corrupted_vector)
    assert "\\rightarrow{OA}" in repaired
    assert "\\frac{-1}{2}" in repaired

    # Case 2: ightarrow without backslash -> \overrightarrow
    missing_bs = "ightarrow{AB} + ightarrow{BC} = ightarrow{AC}"
    repaired_bs = sanitize_latex_text(missing_bs)
    assert "\\overrightarrow{AB}" in repaired_bs
    assert "\\overrightarrow{AC}" in repaired_bs

    # Case 3: rac{-1}{2} without backslash -> \frac{-1}{2}
    missing_frac = "k = rac{-1}{2}"
    repaired_frac = sanitize_latex_text(missing_frac)
    assert "k = \\frac{-1}{2}" in repaired_frac

    # The completed assignment event must not carry text PostgreSQL cannot store.
    corrupted_control_text = "Giải b\x00ài to\x01án\x11 tuyến tính"
    assert sanitize_latex_text(corrupted_control_text) == "Giải bài toán tuyến tính"


def test_validate_generated_rubric_math_flags_wrong_vector_norm_radicand():
    result = LLMRubricSynthesisOutput(
        core_concept="Tính độ dài vectơ",
        final_answer=r"$\left|2\overrightarrow{AB}-\overrightarrow{AC}\right|=3\sqrt{2}$",
        strategy_steps=[],
        method_name="Tọa độ",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Tính độ dài",
                expected_outcome=(
                    r"$\left|2 \overrightarrow{AB} - \overrightarrow{AC}\right| = "
                    r"\sqrt{(3\sqrt{2})^2 + (-3\sqrt{2})^2} = \sqrt{18} = 3\sqrt{2}$."
                ),
            )
        ],
        common_pitfalls=[],
    )

    issues = validate_generated_rubric_math(result)

    assert issues
    assert r"\sqrt{36}" in issues[0]


@pytest.mark.asyncio
async def test_rubric_generator_self_corrects_failed_math_validation(
    mock_retrieval_service,
    mock_llm_client,
):
    """A generated rubric with a deterministic arithmetic contradiction gets one correction pass."""
    mock_retrieval_service.retrieve_reference_rubrics.return_value = []
    bad_result = LLMRubricSynthesisOutput(
        core_concept="Tính độ dài vectơ",
        final_answer=r"$\left|2\overrightarrow{AB}-\overrightarrow{AC}\right|=3\sqrt{2}$",
        strategy_steps=["Đặt tọa độ", "Tính độ dài"],
        method_name="Tọa độ",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Tính độ dài",
                expected_outcome=(
                    r"$\left|2 \overrightarrow{AB} - \overrightarrow{AC}\right| = "
                    r"\sqrt{(3\sqrt{2})^2 + (-3\sqrt{2})^2} = \sqrt{18} = 3\sqrt{2}$."
                ),
            )
        ],
        common_pitfalls=[],
    )
    corrected_result = LLMRubricSynthesisOutput(
        core_concept="Tính độ dài vectơ",
        final_answer=r"$\left|2\overrightarrow{AB}-\overrightarrow{AC}\right|=6$",
        strategy_steps=["Đặt tọa độ", "Tính độ dài"],
        method_name="Tọa độ",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Tính độ dài",
                expected_outcome=(
                    r"$\left|2 \overrightarrow{AB} - \overrightarrow{AC}\right| = "
                    r"\sqrt{(3\sqrt{2})^2 + (-3\sqrt{2})^2} = \sqrt{36} = 6$."
                ),
            )
        ],
        common_pitfalls=[],
    )
    mock_llm_client.create_structured_completion.side_effect = [
        bad_result,
        corrected_result,
    ]

    service = RubricGeneratorService(
        retrieval_service=mock_retrieval_service,
        llm_client=mock_llm_client,
    )

    result = await service.generate_rubric_for_question(
        raw_problem=(
            r"Cho hình vuông $ABCD$ có cạnh bằng $3\sqrt{2}$. "
            r"Tính độ dài của vectơ $2\overrightarrow{AB}-\overrightarrow{AC}$."
        ),
        question_id="q_vector_norm",
        subject="Toán",
        grade=10,
    )

    assert (
        result.final_answer
        == r"$\left|2\overrightarrow{AB}-\overrightarrow{AC}\right|=6$"
    )
    assert mock_llm_client.create_structured_completion.await_count == 2


@pytest.mark.asyncio
async def test_self_contradicting_rag_sample_is_neither_reused_nor_shown_to_the_llm(
    mock_retrieval_service, mock_llm_client
):
    """tuteclass.site: an unconfirmed AI rubric indexed as official kept coming back."""
    poisoned = RetrievalResultItem(
        chunk_id="chunk_bad",
        doc_id="doc_bad",
        chunk_type="PARENT_DOC",
        final_score=0.97,
        vector_score=0.97,
        lexical_score=0.97,
        metadata_score=1.0,
        payload=ChunkPayload(
            doc_id="doc_bad",
            chunk_type="PARENT_DOC",
            subject="Toán",
            grade=9,
            topic="Căn bậc hai",
            raw_problem=r"Rút gọn biểu thức $A=\sqrt{12}+\sqrt{27}-\sqrt{48}$.",
            core_concept="Đưa thừa số ra ngoài dấu căn",
            final_answer=r"$A = 3\sqrt{3}$",
            checkpoints=[
                SemanticCheckpoint(
                    step_order=1,
                    name="Đưa thừa số ra ngoài",
                    expected_outcome=r"$\sqrt{12} = 2\sqrt{3}$",
                ),
                SemanticCheckpoint(
                    step_order=2,
                    name="Kết luận",
                    expected_outcome=r"$A = 1\sqrt{3} = 3$",
                ),
            ],
        ),
        raw_content="Rút gọn biểu thức",
    )
    mock_retrieval_service.retrieve_reference_rubrics.return_value = [poisoned]
    mock_llm_client.create_structured_completion.return_value = (
        LLMRubricSynthesisOutput(
            core_concept="Đưa thừa số ra ngoài dấu căn",
            final_answer=r"$A = \sqrt{3}$",
            strategy_steps=["Đưa thừa số ra ngoài rồi cộng"],
            method_name="Biến đổi căn thức",
            checkpoints=[
                SemanticCheckpoint(
                    step_order=1,
                    name="Đưa thừa số ra ngoài",
                    expected_outcome=r"$A = 2\sqrt{3} + 3\sqrt{3} - 4\sqrt{3}$",
                ),
                SemanticCheckpoint(
                    step_order=2, name="Kết luận", expected_outcome=r"$A = \sqrt{3}$"
                ),
            ],
            common_pitfalls=[],
        )
    )
    service = RubricGeneratorService(mock_retrieval_service, mock_llm_client)

    result = await service.generate_rubric_for_question(
        raw_problem=r"Rút gọn biểu thức $A=\sqrt{12}+\sqrt{27}-\sqrt{48}$.",
        question_id="q_poisoned",
        subject="Toán",
        grade=9,
    )

    mock_llm_client.create_structured_completion.assert_awaited_once()
    prompt = str(mock_llm_client.create_structured_completion.await_args)
    assert "chunk_bad" not in prompt
    assert result.matched_chunk_id is None
    assert result.final_answer == r"$A = \sqrt{3}$"
