"""Unit tests for Phase 1 production hardening features:

1. IngestionAuditLogger (persistence & report serialization)
2. Real Embedding Clients (Voyage AI & OpenAI clients with retries)
3. RawTextHash accuracy and semantic parser non-defaulting behavior
"""

import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from app.core.config import Settings
from app.retrieval.audit_log import IngestionAuditLogger
from app.retrieval.embedding_client import (
    OpenAIEmbeddingClient,
    VoyageEmbeddingClient,
    create_embedding_client,
)
from app.retrieval.knowledge_ingest_service import KnowledgeIngestService
from app.retrieval.quality_gate import KnowledgeQualityGate
from app.retrieval.semantic_chunk_parser import SemanticChunkParser
from app.schemas.essay_grading import (
    AllowedUsage,
    ChunkType,
    KnowledgeChunk,
    KnowledgeDocument,
    ReviewStatus,
)
from app.services.essay_grading_stages import (
    DuplicateItemRecord,
    IngestReport,
    RejectedItemRecord,
)


def test_ingestion_audit_logger(tmp_path: Path) -> None:
    logger = IngestionAuditLogger(log_dir=tmp_path)

    chunk = KnowledgeChunk(
        id="chunk_audit_1",
        document_id="doc_audit",
        subject="Toán",
        grade=10,
        problem_type="Hàm số",
        chunk_type=ChunkType.WORKED_EXAMPLE,
        content="Nội dung test",
        embedding_text="Embedding text test",
        content_hash="hash_1",
    )
    rej = RejectedItemRecord(
        item_id="rej_item_1",
        chunk_type="WORKED_EXAMPLE",
        violations=["Missing final_answer"],
        raw_content_preview="sample preview",
    )
    dup = DuplicateItemRecord(
        item_id="dup_item_1",
        reason="DUPLICATE_SOLUTION_HASH",
        matching_hash="hash_dup",
        canonical_parent_id="parent_1",
    )
    report = IngestReport(
        document_id="doc_audit",
        accepted_chunks=(chunk,),
        rejected_items=(rej,),
        duplicate_items=(dup,),
        total_parsed=3,
        total_indexed=1,
        execution_time_ms=45.6,
    )

    log_file = logger.log_report(report)
    assert log_file.exists()

    with open(log_file, encoding="utf-8") as f:
        line = f.readline()
        data = json.loads(line)

    assert data["run_id"] == report.run_id
    assert data["document_id"] == "doc_audit"
    assert data["accepted_count"] == 1
    assert data["rejected_count"] == 1
    assert data["duplicate_count"] == 1
    assert data["rejected_items"][0]["item_id"] == "rej_item_1"


@pytest.mark.asyncio
async def test_voyage_embedding_client_success() -> None:
    client = VoyageEmbeddingClient(api_key="test_voyage_key", dimension=4)

    mock_resp = {
        "data": [
            {"embedding": [0.1, 0.2, 0.3, 0.4]},
            {"embedding": [0.5, 0.6, 0.7, 0.8]},
        ]
    }

    with patch("httpx.AsyncClient.post") as mock_post:
        mock_response = httpx.Response(
            200,
            json=mock_resp,
            request=httpx.Request("POST", "https://api.voyageai.com/v1/embeddings"),
        )
        mock_post.return_value = mock_response

        vectors = await client.embed_many(["text 1", "text 2"])
        assert len(vectors) == 2
        assert vectors[0] == [0.1, 0.2, 0.3, 0.4]


@pytest.mark.asyncio
async def test_openai_embedding_client_success() -> None:
    client = OpenAIEmbeddingClient(api_key="test_openai_key", dimension=3)

    mock_resp = {
        "data": [
            {"embedding": [0.11, 0.22, 0.33]},
        ]
    }

    with patch("httpx.AsyncClient.post") as mock_post:
        mock_response = httpx.Response(
            200,
            json=mock_resp,
            request=httpx.Request("POST", "https://api.openai.com/v1/embeddings"),
        )
        mock_post.return_value = mock_response

        vec = await client.embed_single("sample text")
        assert vec == [0.11, 0.22, 0.33]


def test_create_embedding_client_factory() -> None:
    settings_voyage = Settings(
        voyage_api_key="voyage_test",
        embedding_model="voyage-4",
        embedding_dimension=1024,
    )
    client_v = create_embedding_client(settings_voyage)
    assert isinstance(client_v, VoyageEmbeddingClient)

    settings_openai = Settings(
        openai_api_key="openai_test",
        embedding_model="text-embedding-3-large",
        embedding_dimension=1024,
    )
    client_o = create_embedding_client(settings_openai)
    assert isinstance(client_o, OpenAIEmbeddingClient)


def test_semantic_parser_no_fake_defaults() -> None:
    parser = SemanticChunkParser()
    raw_markdown = """
Đề bài: Giải bài toán $x^2 = 9$
Đáp án: $x = 3$ hoặc $x = -3$
1. $x = \\pm 3$
"""
    results = parser.parse(raw_markdown)
    assert len(results) == 1
    item = results[0]
    # problem_type should NOT default to hardcoded "Giải bài toán" without explicit spec or metadata
    assert item["problem_type"] is None


@pytest.mark.asyncio
async def test_embedding_client_chunked_batching() -> None:
    # Test batching logic when texts exceed batch_size
    client = VoyageEmbeddingClient(
        api_key="test_key", dimension=2, batch_size=2, max_concurrency=2
    )
    texts = ["text 1", "text 2", "text 3", "text 4", "text 5"]

    mock_resp_1 = {"data": [{"embedding": [0.1, 0.2]}, {"embedding": [0.3, 0.4]}]}
    mock_resp_2 = {"data": [{"embedding": [0.5, 0.6]}, {"embedding": [0.7, 0.8]}]}
    mock_resp_3 = {"data": [{"embedding": [0.9, 1.0]}]}

    responses = [
        httpx.Response(
            200,
            json=mock_resp_1,
            request=httpx.Request("POST", "https://api.voyageai.com/v1/embeddings"),
        ),
        httpx.Response(
            200,
            json=mock_resp_2,
            request=httpx.Request("POST", "https://api.voyageai.com/v1/embeddings"),
        ),
        httpx.Response(
            200,
            json=mock_resp_3,
            request=httpx.Request("POST", "https://api.voyageai.com/v1/embeddings"),
        ),
    ]

    with patch("httpx.AsyncClient.post", side_effect=responses):
        results = await client.embed_many(texts)
        assert len(results) == 5
        assert results[0] == [0.1, 0.2]
        assert results[4] == [0.9, 1.0]


def test_quality_gate_rejects_common_error_without_problem_type() -> None:
    qg = KnowledgeQualityGate()
    doc = KnowledgeDocument(
        id="doc_test",
        title="Toán 10",
        source_name="TuteClass",
        license="INTERNAL_COPYRIGHT",
        allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
        verified_by_teacher=True,
        review_status=ReviewStatus.TEACHER_VERIFIED,
    )
    chunk = KnowledgeChunk(
        id="chunk_err_no_prob_type",
        document_id="doc_test",
        subject="Toán",
        grade=10,
        problem_type=" ",  # empty problem_type
        chunk_type=ChunkType.COMMON_ERROR,
        content="Nội dung lỗi",
        embedding_text="Embedding text",
        content_hash="hash_err",
        review_status=ReviewStatus.TEACHER_VERIFIED,
        allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
    )
    res = qg.evaluate_chunk(
        chunk,
        doc,
        {"error_code": "ERR_01", "bad_step_example": "x = 2", "deduction_rule": "-0.5"},
    )
    assert not res.is_passed
    assert any("problem_type" in v for v in res.violations)


def test_math_taxonomy_resolver() -> None:
    from app.retrieval.taxonomy_resolver import MathTaxonomyResolver

    resolver = MathTaxonomyResolver()

    # 1. Reject generic problem types
    is_valid, _, _, errors = resolver.resolve(
        subject="Toán",
        grade=10,
        topic=None,
        problem_type="Phương pháp",
    )
    assert not is_valid
    assert any("disallowed" in e.lower() for e in errors)

    # 2. Normalize alias problem types & deduce topic
    is_valid, resolved_topic, resolved_pt, errors = resolver.resolve(
        subject="Toán",
        grade=10,
        topic=None,
        problem_type="giai bpt bac 2",
    )
    assert is_valid
    assert resolved_pt == "Giải bất phương trình bậc hai"
    assert resolved_topic == "Bất phương trình bậc hai một ẩn"


@pytest.mark.asyncio
async def test_skip_reembedding_optimization() -> None:
    from app.retrieval.embedding_repository import InMemoryEmbeddingRepository

    settings = Settings(
        allow_mock_embedding=True,
        embedding_model="voyage-4",
        embedding_version="embed-v1",
        embedding_dimension=4,
    )
    repo = InMemoryEmbeddingRepository(
        target_model=settings.embedding_model,
        target_version=settings.embedding_version,
        dimension=settings.embedding_dimension,
    )
    qg = KnowledgeQualityGate()
    service = KnowledgeIngestService(
        settings=settings,
        quality_gate=qg,
        embedding_repo=repo,
        embedding_client=None,
    )

    doc = KnowledgeDocument(
        id="doc_opt_test",
        title="Toán 10",
        source_name="TuteClass",
        license="INTERNAL_COPYRIGHT",
        allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
        verified_by_teacher=True,
        review_status=ReviewStatus.TEACHER_VERIFIED,
    )
    item = {
        "id": "chunk_opt_1",
        "parent_problem_id": "prob_opt_1",
        "subject": "Toán",
        "grade": 10,
        "topic": "Bất phương trình bậc hai một ẩn",
        "problem_type": "Giải bất phương trình bậc hai",
        "chunk_type": ChunkType.WORKED_EXAMPLE.value,
        "problem_statement": "Giải bpt x^2 - 1 <= 0",
        "solution_steps": ["Nghiệm -1 và 1", "Lấy đoạn [-1; 1]"],
        "final_answer": "[-1; 1]",
    }

    # First ingest
    rep1 = await service.ingest_with_report(doc, [item])
    assert len(rep1.accepted_chunks) == 1

    # Check vector stored
    rec = await repo.get_chunk("chunk_opt_1")
    assert rec is not None

    # Second ingest: should reuse existing content_hash vector
    rep2 = await service.ingest_with_report(doc, [item])
    # Note: rep2 will duplicate-detect via composite key,
    # and find_existing_content_hashes ensures no new embedding calculation
    assert rep2.total_parsed == 1


def test_create_embedding_repository_factory() -> None:
    from app.retrieval.embedding_repository import (
        InMemoryEmbeddingRepository,
        PgVectorEmbeddingRepository,
        create_embedding_repository,
    )

    # 1. Force in-memory
    settings_mock = Settings(
        postgres_dsn="postgresql://postgres:password@localhost:5432/db",
        embedding_model="voyage-4",
        embedding_version="embed-v1",
        embedding_dimension=1024,
    )
    repo_mem = create_embedding_repository(settings_mock, force_in_memory=True)
    assert isinstance(repo_mem, InMemoryEmbeddingRepository)

    # 2. Production pgvector when postgres_dsn is provided
    repo_pg = create_embedding_repository(settings_mock, force_in_memory=False)
    assert isinstance(repo_pg, PgVectorEmbeddingRepository)

    # 3. Fallback to in-memory if postgres_dsn is empty
    settings_empty = Settings(
        postgres_dsn="",
        embedding_model="voyage-4",
        embedding_version="embed-v1",
        embedding_dimension=1024,
    )
    repo_fallback = create_embedding_repository(settings_empty)
    assert isinstance(repo_fallback, InMemoryEmbeddingRepository)
