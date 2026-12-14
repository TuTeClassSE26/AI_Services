"""Regression coverage for grading failures, retrieval ranking, and private logs."""

import logging
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from app.clients.voyage_client import VoyageClient
from app.core.config import Settings
from app.core.exceptions import (
    GradingValidationError,
    PermanentJobError,
    RetryableJobError,
)
from app.main import app
from app.pipelines.essay_grading_pipeline import EssayGradingInput, EssayGradingPipeline
from app.schemas.chunk import ChunkPayload, SemanticCheckpoint
from app.schemas.essay_grading import ExtractedStudentStep
from app.services.essay_grading.retrieval_service import HybridRetrievalService
from fastapi.testclient import TestClient


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", [RetryableJobError("timeout"), PermanentJobError("auth")]
)
async def test_synthesis_failure_never_grades_with_placeholder(failure):
    alignment, retrieval, generator = AsyncMock(), AsyncMock(), AsyncMock()
    generator.generate_rubric_for_question.side_effect = failure
    pipeline = EssayGradingPipeline(alignment, retrieval, generator)
    grading_input = EssayGradingInput(
        "submission",
        "question",
        "Private problem",
        [ExtractedStudentStep(step_index=1, raw_text="x=2", confidence=1.0)],
    )
    with pytest.raises(type(failure)):
        await pipeline.grade_single_question(grading_input)
    alignment.evaluate_steps_tiered.assert_not_called()


@pytest.mark.asyncio
async def test_malformed_teacher_rubric_does_not_trigger_synthesis():
    generator = AsyncMock()
    pipeline = EssayGradingPipeline(AsyncMock(), AsyncMock(), generator)
    grading_input = EssayGradingInput(
        "submission",
        "question",
        "Problem",
        [ExtractedStudentStep(step_index=1, raw_text="x=2", confidence=1.0)],
        reference_method="{broken JSON",
    )
    with pytest.raises(GradingValidationError):
        await pipeline.grade_single_question(grading_input)
    generator.generate_rubric_for_question.assert_not_called()


def row(chunk_id, method, content, quality=4):
    payload = ChunkPayload(
        doc_id="doc",
        chunk_type="CHILD_METHOD",
        subject="Toán",
        grade=10,
        topic="Algebra",
        core_concept="Equation",
        final_answer="x=2",
        raw_problem="PRIVATE_PROBLEM",
        method_name=method,
        source_quality_rank=quality,
        checkpoints=[
            SemanticCheckpoint(step_order=1, name="Solve", expected_outcome="x=2")
        ],
    )
    return {
        "Id": chunk_id,
        "Content": content,
        "DocType": "CHILD_METHOD",
        "Subject": "Toán",
        "Grade": 10,
        "Metadata": payload.model_dump(),
        "vec_score": 0.9,
    }


@pytest.mark.asyncio
async def test_ranking_uses_quality_diversity_and_duplicate_penalty(caplog):
    service = HybridRetrievalService(embedding_service=AsyncMock(), settings=Settings())
    connection = AsyncMock()
    connection.fetch.return_value = [
        row("weak", "same", "PRIVATE_PROBLEM same", quality=4),
        row("strong", "same", "PRIVATE_PROBLEM same", quality=1),
        row("diverse", "other", "PRIVATE_PROBLEM other", quality=4),
        {"Id": "broken", "Metadata": "{invalid"},
    ]
    with caplog.at_level(logging.DEBUG):
        results = await service._retrieve_rubrics_with_vector(
            connection,
            "PRIVATE_PROBLEM",
            [1.0],
            "Toán",
            10,
            None,
            None,
            3,
        )
    assert [result.chunk_id for result in results] == ["strong", "diverse", "weak"]
    assert "broken" in caplog.text
    assert "PRIVATE_PROBLEM" not in caplog.text


@pytest.mark.asyncio
async def test_cached_batch_does_not_open_database():
    service = HybridRetrievalService(embedding_service=AsyncMock(), settings=Settings())
    service._cache.set("None:None:None:None:None:3:cached", [])
    service.get_db_connection = AsyncMock()
    assert await service.retrieve_reference_rubrics_batch(
        [{"query_text": "cached"}]
    ) == [[]]
    service.get_db_connection.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status, error_type",
    [(429, RetryableJobError), (503, RetryableJobError), (401, PermanentJobError)],
)
async def test_voyage_classifies_provider_errors_without_local_retry(
    status, error_type
):
    client = VoyageClient(Settings(voyage_api_key="test", embedding_dimension=2))
    response = httpx.Response(
        status, request=httpx.Request("POST", "https://example.test")
    )
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=response)) as post:
        with pytest.raises(error_type):
            await client.create_embeddings(["Private content"])
        assert post.await_count == 1


def test_validation_does_not_log_or_echo_body(caplog):
    with caplog.at_level(logging.WARNING):
        response = TestClient(app).post(
            "/api/v1/essay-grading/generate-rubric",
            json={"secret": "PRIVATE_INPUT"},
        )
    assert response.status_code == 422
    assert "PRIVATE_INPUT" not in response.text
    assert "PRIVATE_INPUT" not in caplog.text


@pytest.mark.asyncio
async def test_transient_embedding_failure_uses_lexical_retrieval(caplog):
    embedding = AsyncMock()
    embedding.embed_query.side_effect = RetryableJobError("provider unavailable")
    service = HybridRetrievalService(embedding_service=embedding, settings=Settings())
    connection = AsyncMock()
    connection.fetch.return_value = [row("lexical", "solve", "PRIVATE_PROBLEM")]
    service.get_db_connection = AsyncMock(return_value=connection)
    with caplog.at_level(logging.DEBUG):
        results = await service.retrieve_reference_rubrics("PRIVATE_PROBLEM")
        cached = await service.retrieve_reference_rubrics("PRIVATE_PROBLEM")
    assert results == cached
    assert results[0].vector_score == 0.9  # fake DB row; SQL fallback sets this to zero
    assert "<=>" not in connection.fetch.call_args.args[0]
    assert "PRIVATE_PROBLEM" not in caplog.text
    connection.close.assert_awaited_once()
    embedding.embed_query.assert_awaited_once()


@pytest.mark.asyncio
async def test_voyage_validates_and_orders_embedding_results():
    client = VoyageClient(Settings(voyage_api_key="test", embedding_dimension=2))
    response = httpx.Response(
        200,
        request=httpx.Request("POST", "https://example.test"),
        json={
            "data": [
                {"index": 1, "embedding": [3, 4]},
                {"index": 0, "embedding": [1, 2]},
            ]
        },
    )
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=response)):
        assert await client.create_embeddings(["first", "second"]) == [
            [1.0, 2.0],
            [3.0, 4.0],
        ]


@pytest.mark.asyncio
async def test_voyage_rejects_incomplete_embedding_batch():
    client = VoyageClient(Settings(voyage_api_key="test", embedding_dimension=2))
    response = httpx.Response(
        200,
        request=httpx.Request("POST", "https://example.test"),
        json={"data": []},
    )
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=response)):
        with pytest.raises(
            RetryableJobError, match="Invalid Voyage embedding response"
        ):
            await client.create_embeddings(["first"])


@pytest.mark.parametrize("content", ['{"items": [}', '[{"broken":} ]'])
def test_invalid_structured_knowledge_never_becomes_markdown(content):
    from app.core.exceptions import JobValidationError
    from app.retrieval.semantic_chunk_parser import SemanticChunkParser

    with pytest.raises(JobValidationError, match="Invalid structured knowledge JSON"):
        SemanticChunkParser().parse(content)
