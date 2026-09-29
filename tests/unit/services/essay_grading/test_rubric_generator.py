"""Unit tests for RubricGeneratorService RAG similarity threshold bypass logic."""

from unittest.mock import AsyncMock, MagicMock
import pytest

from app.schemas.chunk import ChunkPayload, SemanticCheckpoint, SolutionMethod
from app.services.essay_grading.retrieval_service import RetrievalResultItem
from app.services.essay_grading.rubric_generator import LLMRubricSynthesisOutput, RubricGeneratorService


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
            SemanticCheckpoint(step_order=1, name="Chuyển vế", expected_outcome="2x = -4"),
            SemanticCheckpoint(step_order=2, name="Chia 2 vế", expected_outcome="x = -2"),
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
    mock_llm_client.create_structured_completion.return_value = LLMRubricSynthesisOutput(
        core_concept="Phương trình bậc nhất",
        final_answer="x = -2",
        strategy_steps=["Chuyển vế và chia"],
        method_name="Phương pháp đại số SGK",
        checkpoints=[
            SemanticCheckpoint(step_order=1, name="Chuyển vế", expected_outcome="2x = -4"),
            SemanticCheckpoint(step_order=2, name="Chia 2 vế", expected_outcome="x = -2"),
        ],
        common_pitfalls=["Nhầm dấu khi chuyển vế"],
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
    mock_llm_client.create_structured_completion.assert_awaited_once()
