"""Unit tests for PgVectorEmbeddingRepository using mocked asyncpg connection pool."""

from unittest.mock import AsyncMock, MagicMock
import pytest
from app.retrieval.embedding_repository import PgVectorEmbeddingRepository, StoredChunkRecord
from app.schemas.essay_grading import AllowedUsage, ChunkType, KnowledgeChunk, ReviewStatus
from app.services.essay_grading_stages import EmbeddingVector


@pytest.fixture
def mock_pool() -> MagicMock:
    pool = MagicMock()
    conn = AsyncMock()
    
    # Setup async context manager for pool.acquire()
    acquire_ctx = MagicMock()
    acquire_ctx.__aenter__ = AsyncMock(return_value=conn)
    acquire_ctx.__aexit__ = AsyncMock(return_value=None)
    pool.acquire = MagicMock(return_value=acquire_ctx)
    
    # Setup async context manager for conn.transaction()
    tx_ctx = MagicMock()
    tx_ctx.__aenter__ = AsyncMock(return_value=None)
    tx_ctx.__aexit__ = AsyncMock(return_value=None)
    conn.transaction = MagicMock(return_value=tx_ctx)
    
    return pool


@pytest.fixture
def pg_repo(mock_pool: MagicMock) -> PgVectorEmbeddingRepository:
    return PgVectorEmbeddingRepository(
        connection_url="postgresql://user:pass@localhost:5434/testdb",
        target_model="voyage-4",
        target_version="embed-v1",
        dimension=1024,
        pool=mock_pool,
    )


@pytest.fixture
def sample_chunk() -> KnowledgeChunk:
    return KnowledgeChunk(
        id="chunk_test_1",
        document_id="doc_test_1",
        subject="Toán",
        grade=10,
        problem_type="Phương trình",
        chunk_type=ChunkType.WORKED_EXAMPLE,
        content="Nội dung bài toán",
        embedding_text="Môn Toán lớp 10",
        content_hash="ch_1",
        normalized_problem_hash="ph_1",
        normalized_solution_hash="sh_1",
        embedding_model="voyage-4",
        embedding_version="embed-v1",
        review_status=ReviewStatus.TEACHER_VERIFIED,
        allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
    )


@pytest.fixture
def sample_vector() -> EmbeddingVector:
    return EmbeddingVector(
        values=tuple(0.05 for _ in range(1024)),
        model_name="voyage-4",
        model_version="embed-v1",
        dimension=1024,
    )


@pytest.mark.asyncio
async def test_pgvector_save_chunk_executes_upsert(
    pg_repo: PgVectorEmbeddingRepository,
    mock_pool: MagicMock,
    sample_chunk: KnowledgeChunk,
    sample_vector: EmbeddingVector,
) -> None:
    await pg_repo.save_chunk(sample_chunk, sample_vector)
    
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    assert conn.execute.called
    args = conn.execute.call_args[0]
    sql = args[0]
    assert "INSERT INTO knowledge_chunks" in sql
    assert 'ON CONFLICT ("Id") DO UPDATE' in sql
    assert str(args[1]) == str(pg_repo._ensure_uuid(sample_chunk.id))


@pytest.mark.asyncio
async def test_pgvector_bulk_save_in_transaction(
    pg_repo: PgVectorEmbeddingRepository,
    mock_pool: MagicMock,
    sample_chunk: KnowledgeChunk,
    sample_vector: EmbeddingVector,
) -> None:
    count = await pg_repo.bulk_save([(sample_chunk, sample_vector)])
    assert count == 1
    
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    assert conn.transaction.called
    assert conn.execute.called


@pytest.mark.asyncio
async def test_pgvector_find_existing_hashes_query(
    pg_repo: PgVectorEmbeddingRepository,
    mock_pool: MagicMock,
) -> None:
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetch.return_value = [
        {
            "Id": "c1",
            "Content": "Content",
            "Embedding": [0.1] * 1024,
            "ContentHash": "ch1",
            "RawTextHash": "ph1",
            "Metadata": {
                "document_id": "d1",
                "parent_problem_id": "p1",
                "normalized_problem_hash": "ph1",
                "normalized_solution_hash": "sh1",
                "embedding_model": "voyage-4",
                "embedding_version": "embed-v1",
                "problem_type": "Phương trình",
            },
            "DocType": "WORKED_EXAMPLE",
            "Subject": "Toán",
            "Grade": 10,
            "IsVerified": True,
            "GovernanceStatus": "PRODUCTION_ALLOWED",
        }
    ]

    probs, sols = await pg_repo.find_existing_hashes(["ph1", "ph2"], ["sh1"])
    assert "ph1" in probs
    assert probs["ph1"].chunk.id == "c1"
    assert "sh1" in sols
    assert sols["sh1"].chunk.id == "c1"
