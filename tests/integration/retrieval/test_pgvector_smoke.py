"""Smoke integration test for live PostgreSQL + pgvector container.

Skipped gracefully if PostgreSQL on port 5434 or configured host is unreachable.
"""

from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from app.core.config import get_settings
from app.retrieval.embedding_repository import PgVectorEmbeddingRepository
from app.schemas.essay_grading import (
    AllowedUsage,
    ChunkType,
    KnowledgeChunk,
    ReviewStatus,
)
from app.services.essay_grading_stages import EmbeddingVector


@pytest.mark.asyncio
async def test_live_pgvector_smoke() -> None:
    settings = get_settings()
    repo = PgVectorEmbeddingRepository(
        connection_url=settings.postgres_dsn,
        target_model=settings.embedding_model,
        target_version=settings.embedding_version,
        dimension=settings.embedding_dimension,
    )

    try:
        pool = await repo.get_pool()
        async with pool.acquire() as conn:
            # Check if pgvector extension and table exist
            table_exists = await conn.fetchval(
                "SELECT EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'knowledge_chunks');"
            )
            if not table_exists:
                pytest.skip(
                    "knowledge_chunks table does not exist yet on target database."
                )
    except Exception:
        pytest.skip("Live PostgreSQL database is unreachable")

    async with pool.acquire() as connection:
        async with connection.transaction():
            await connection.execute(f"""
                CREATE TEMP TABLE knowledge_chunks (
                    "Id" uuid PRIMARY KEY, "Content" text, "Embedding" vector({settings.embedding_dimension}),
                    "ContentHash" text, "RawTextHash" text, "Metadata" jsonb,
                    "DocType" text, "Subject" text, "Grade" integer,
                    "IsVerified" boolean, "GovernanceStatus" text,
                    "CreatedAt" timestamptz, "UpdatedAt" timestamptz
                ) ON COMMIT DROP
            """)

            class TransactionPool:
                """Keep repository calls on the isolated temporary-table connection."""

                @asynccontextmanager
                async def acquire(self):
                    yield connection

            repo._pool = TransactionPool()
            chunk = KnowledgeChunk(
                id=str(uuid4()),
                document_id=str(uuid4()),
                subject="Toán",
                grade=10,
                problem_type="Phương trình bậc hai",
                chunk_type=ChunkType.WORKED_EXAMPLE,
                content="Giải bài toán $x^2 - 4 = 0$",
                embedding_text="Môn Toán lớp 10 Giải phương trình $x^2 - 4 = 0$",
                content_hash="smoke_hash_1",
                normalized_problem_hash="smoke_prob_1",
                normalized_solution_hash="smoke_sol_1",
                embedding_model=settings.embedding_model,
                embedding_version=settings.embedding_version,
                review_status=ReviewStatus.TEACHER_VERIFIED,
                allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
            )

            vec = EmbeddingVector(
                values=tuple(0.01 for _ in range(settings.embedding_dimension)),
                model_name=settings.embedding_model,
                model_version=settings.embedding_version,
                dimension=settings.embedding_dimension,
            )

            # 1. Save chunk
            await repo.save_chunk(chunk, vec)

            # 2. Retrieve chunk
            retrieved = await repo.get_chunk(chunk.id)
            assert retrieved is not None
            assert retrieved.chunk.id == chunk.id
            assert len(retrieved.vector.values) == settings.embedding_dimension

            # 3. Batch hash query
            probs, sols = await repo.find_existing_hashes(
                [chunk.normalized_problem_hash], [chunk.normalized_solution_hash]
            )
            assert chunk.normalized_problem_hash in probs
            assert chunk.normalized_solution_hash in sols

            # 4. Clean up
            deleted = await repo.delete_chunk(chunk.id)
            assert deleted is True
