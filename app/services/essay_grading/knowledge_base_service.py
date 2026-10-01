"""PostgreSQL + pgvector Knowledge Base Storage Service."""

import hashlib
import json
import logging
from pathlib import Path
from typing import Any
import asyncpg
from pgvector.asyncpg import register_vector
from app.core.config import Settings, get_settings
from app.schemas.chunk import DistilledRubricDocument, KnowledgeChunk
from app.services.embedding_service import EmbeddingService

logger = logging.getLogger(__name__)


class KnowledgeBaseService:
    """Manage storing, querying, and incrementally syncing knowledge chunks in PostgreSQL.

    Directly compatible with C# Backend schema (TuteClass.Domain.Entities.Ai.KnowledgeChunk).
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.dsn = self.settings.postgres_dsn

    async def get_connection(self) -> asyncpg.Connection:
        """Initialize connection and register pgvector extension type."""
        conn = await asyncpg.connect(self.dsn)
        await register_vector(conn)
        return conn

    @staticmethod
    def compute_sha256(text: str) -> str:
        """Compute SHA-256 hex digest for idempotency."""
        return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()

    async def ensure_unique_constraint(self, conn: asyncpg.Connection) -> None:
        """Ensure ContentHash unique constraint exists for safe ON CONFLICT upsert."""
        await conn.execute("""
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint WHERE conname = 'uq_knowledge_chunks_content_hash'
                ) THEN
                    ALTER TABLE knowledge_chunks ADD CONSTRAINT uq_knowledge_chunks_content_hash UNIQUE ("ContentHash");
                END IF;
            END $$;
        """)

    async def get_existing_content_hashes(self, conn: asyncpg.Connection) -> set[str]:
        """Fetch all existing ContentHash values currently indexed in the database."""
        rows = await conn.fetch('SELECT "ContentHash" FROM knowledge_chunks WHERE "ContentHash" IS NOT NULL;')
        return {r["ContentHash"] for r in rows}

    async def upsert_chunks(
        self,
        chunks: list[KnowledgeChunk],
        embeddings: list[list[float]],
    ) -> int:
        """Upsert a list of chunks and their embedding vectors into knowledge_chunks.

        Args:
            chunks: List of KnowledgeChunk items to save.
            embeddings: Corresponding 1024-dim vectors.

        Returns:
            Number of successfully inserted or updated records.
        """
        if len(chunks) != len(embeddings):
            raise ValueError("Số lượng chunks và embeddings không khớp nhau.")

        if not chunks:
            return 0

        conn = await self.get_connection()
        try:
            await self.ensure_unique_constraint(conn)
            has_emb_col = await conn.fetchval("""
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.columns 
                    WHERE table_name = 'knowledge_chunks' AND column_name = 'Embedding'
                );
            """)
            success_count = 0

            async with conn.transaction():
                for chunk, embedding in zip(chunks, embeddings):
                    content_hash = self.compute_sha256(chunk.embedding_text)
                    raw_text_hash = self.compute_sha256(chunk.payload.raw_problem)

                    meta_dict = chunk.payload.model_dump()
                    meta_dict["normalized_problem_hash"] = raw_text_hash
                    meta_dict["normalized_solution_hash"] = self.compute_sha256(
                        chunk.payload.final_answer
                    )
                    metadata_json = json.dumps(meta_dict, ensure_ascii=False)

                    if has_emb_col:
                        upsert_sql = """
                        INSERT INTO knowledge_chunks (
                            "Content",
                            "Embedding",
                            "ContentHash",
                            "RawTextHash",
                            "Metadata",
                            "DocType",
                            "Subject",
                            "Grade",
                            "IsVerified",
                            "GovernanceStatus",
                            "CreatedAt",
                            "UpdatedAt"
                        ) VALUES ($1, $2, $3, $4, $5::jsonb, $6, $7, $8, $9, $10, NOW(), NOW())
                        ON CONFLICT ("ContentHash") DO UPDATE SET
                            "Content" = EXCLUDED."Content",
                            "Embedding" = EXCLUDED."Embedding",
                            "Metadata" = EXCLUDED."Metadata",
                            "DocType" = EXCLUDED."DocType",
                            "Subject" = EXCLUDED."Subject",
                            "Grade" = EXCLUDED."Grade",
                            "UpdatedAt" = NOW()
                        RETURNING "Id";
                        """
                        chunk_id = await conn.fetchval(
                            upsert_sql,
                            chunk.embedding_text,
                            embedding,
                            content_hash,
                            raw_text_hash,
                            metadata_json,
                            chunk.chunk_type,
                            chunk.payload.subject,
                            chunk.payload.grade,
                            True,
                            "approved",
                        )
                    else:
                        upsert_sql = """
                        INSERT INTO knowledge_chunks (
                            "Content",
                            "ContentHash",
                            "RawTextHash",
                            "Metadata",
                            "DocType",
                            "Subject",
                            "Grade",
                            "IsVerified",
                            "GovernanceStatus",
                            "CreatedAt",
                            "UpdatedAt"
                        ) VALUES ($1, $2, $3, $4::jsonb, $5, $6, $7, $8, $9, NOW(), NOW())
                        ON CONFLICT ("ContentHash") DO UPDATE SET
                            "Content" = EXCLUDED."Content",
                            "Metadata" = EXCLUDED."Metadata",
                            "DocType" = EXCLUDED."DocType",
                            "Subject" = EXCLUDED."Subject",
                            "Grade" = EXCLUDED."Grade",
                            "UpdatedAt" = NOW()
                        RETURNING "Id";
                        """
                        chunk_id = await conn.fetchval(
                            upsert_sql,
                            chunk.embedding_text,
                            content_hash,
                            raw_text_hash,
                            metadata_json,
                            chunk.chunk_type,
                            chunk.payload.subject,
                            chunk.payload.grade,
                            True,
                            "approved",
                        )

                    # Đồng bộ sang bảng knowledge_chunk_embeddings (multi-version storage)
                    if chunk_id:
                        embedding_sql = """
                        INSERT INTO knowledge_chunk_embeddings (
                            "Id",
                            "KnowledgeChunkId",
                            "EmbeddingVersion",
                            "ModelName",
                            "Dimensions",
                            "Embedding",
                            "CreatedAt",
                            "UpdatedAt"
                        ) VALUES (
                            gen_random_uuid(),
                            $1,
                            $2,
                            $3,
                            $4,
                            $5,
                            NOW(),
                            NOW()
                        );
                        """
                        # Kiểm tra xem đã có record embedding cho chunk này với version hiện tại chưa
                        exists = await conn.fetchval(
                            'SELECT 1 FROM knowledge_chunk_embeddings WHERE "KnowledgeChunkId" = $1 AND "EmbeddingVersion" = $2;',
                            chunk_id,
                            self.settings.embedding_version,
                        )
                        if not exists:
                            await conn.execute(
                                embedding_sql,
                                chunk_id,
                                self.settings.embedding_version,
                                self.settings.embedding_model,
                                self.settings.embedding_dimension,
                                embedding,
                            )
                        else:
                            await conn.execute(
                                """
                                UPDATE knowledge_chunk_embeddings
                                SET "Embedding" = $1, "ModelName" = $2, "Dimensions" = $3, "UpdatedAt" = NOW()
                                WHERE "KnowledgeChunkId" = $4 AND "EmbeddingVersion" = $5;
                                """,
                                embedding,
                                self.settings.embedding_model,
                                self.settings.embedding_dimension,
                                chunk_id,
                                self.settings.embedding_version,
                            )

                    success_count += 1

            logger.info(
                "Successfully upserted %d chunks to PostgreSQL knowledge_chunks & knowledge_chunk_embeddings",
                success_count,
            )
            return success_count

        finally:
            await conn.close()

    async def delete_chunks_by_question_id(self, conn: asyncpg.Connection, question_id: str) -> int:
        """Delete all knowledge chunks associated with a specific question_id or doc_id from pgvector."""
        if not question_id:
            return 0

        result = await conn.execute(
            """
            DELETE FROM knowledge_chunks 
            WHERE "Metadata"->>'question_id' = $1 
               OR "Metadata"->>'doc_id' = $1;
            """,
            str(question_id),
        )
        try:
            deleted_count = int(result.split()[-1])
        except Exception:
            deleted_count = 0
        logger.info("Deleted %d existing chunks for question_id=%s from knowledge_chunks", deleted_count, question_id)
        return deleted_count

    async def ingest_official_rubric(
        self,
        doc: DistilledRubricDocument,
    ) -> int:
        """Chunk, embed, and ingest/overwrite an official verified rubric into pgvector.

        Only rubrics with is_official=True should be passed to this method.
        Existing chunks matching doc.id / doc.question_id will be deleted first to prevent duplicate/stale chunks.
        """
        from app.services.essay_grading.chunking_service import ChunkingService

        doc_id = getattr(doc, "id", None) or getattr(doc, "question_id", "")
        chunker = ChunkingService()
        chunks = chunker.chunk_rubric_document(doc)
        if not chunks:
            logger.warning("No chunks generated for question_id=%s", doc_id)
            return 0

        # Step 1: Delete stale chunks for this question_id if any exist
        conn = await self.get_connection()
        try:
            await self.ensure_unique_constraint(conn)
            await self.delete_chunks_by_question_id(conn, doc_id)
        finally:
            await conn.close()

        # Step 2: Embed chunks using Voyage AI / EmbeddingService
        embed_service = EmbeddingService(settings=self.settings)
        texts_to_embed = [c.embedding_text for c in chunks]
        embeddings = await embed_service.embed_texts(texts_to_embed, input_type="document")

        # Step 3: Upsert into PostgreSQL pgvector
        inserted_count = await self.upsert_chunks(chunks, embeddings)
        logger.info(
            "Successfully ingested official rubric question_id=%s with %d chunks into pgvector",
            doc_id,
            inserted_count,
        )
        return inserted_count

    async def sync_seed_rubrics(
        self,
        seed_dir_path: str = "data/seed_rubrics",
        force_reindex: bool | None = None,
    ) -> int:
        """Scan rubric JSONs and incrementally embed/upsert only new or modified chunks.

        Avoids sending duplicate requests to Voyage AI (Zero token cost on restart).

        Args:
            seed_dir_path: Root directory containing seed JSON files.
            force_reindex: If True, bypass hash check and re-embed all chunks.

        Returns:
            Number of new or updated chunks indexed.
        """
        seed_path = Path(seed_dir_path)
        if not seed_path.exists():
            logger.warning("Seed path %s does not exist, skipping sync", seed_dir_path)
            return 0

        # 1. Parse seed files (single file or entire directory)
        from app.services.essay_grading.chunking_service import ChunkingService
        chunker = ChunkingService()
        all_docs: list[DistilledRubricDocument] = []

        files = [seed_path] if seed_path.is_file() else sorted(seed_path.rglob("*.json"))

        for f in files:
            try:
                with open(f, "r", encoding="utf-8") as fp:
                    data = json.load(fp)
                    if isinstance(data, list):
                        for item in data:
                            all_docs.append(DistilledRubricDocument(**item))
                    elif isinstance(data, dict):
                        all_docs.append(DistilledRubricDocument(**data))
            except Exception as e:
                logger.error("Failed to parse seed rubric file %s: %s", f, e)

        if not all_docs:
            logger.info("No rubric documents found in %s", seed_dir_path)
            return 0

        # 2. Chunk documents
        all_chunks = chunker.split_documents(all_docs)
        logger.info(
            "Parsed %d documents into %d chunks for incremental sync",
            len(all_docs),
            len(all_chunks),
        )

        # 3. Check for existing ContentHash in PostgreSQL
        is_force = force_reindex if force_reindex is not None else self.settings.knowledge_base_force_reindex
        chunks_to_embed: list[KnowledgeChunk] = []

        if is_force:
            logger.warning("Force reindex is ENABLED. Re-embedding all %d chunks", len(all_chunks))
            chunks_to_embed = all_chunks
        else:
            conn = await self.get_connection()
            try:
                await self.ensure_unique_constraint(conn)
                existing_hashes = await self.get_existing_content_hashes(conn)
                logger.info("Found %d existing content hashes in PostgreSQL", len(existing_hashes))

                for c in all_chunks:
                    c_hash = self.compute_sha256(c.embedding_text)
                    if c_hash not in existing_hashes:
                        chunks_to_embed.append(c)
            finally:
                await conn.close()

        if not chunks_to_embed:
            logger.info("Knowledge Base is already UP-TO-DATE. 0 API calls required")
            return 0

        # 4. Embed and Upsert ONLY the diff chunks
        logger.info(
            "Detected %d new or modified chunks. Requesting Voyage AI embeddings...",
            len(chunks_to_embed),
        )
        embed_service = EmbeddingService(settings=self.settings)
        texts_to_embed = [c.embedding_text for c in chunks_to_embed]
        embeddings = await embed_service.embed_texts(texts_to_embed, input_type="document")

        inserted = await self.upsert_chunks(chunks_to_embed, embeddings)
        logger.info("Successfully synced %d new chunks to PostgreSQL", inserted)
        return inserted
