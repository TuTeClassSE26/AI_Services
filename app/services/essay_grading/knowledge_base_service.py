"""PostgreSQL + pgvector Knowledge Base Storage Service."""

import hashlib
import json
import logging
from collections import Counter
from pathlib import Path

import asyncpg
from pgvector.asyncpg import register_vector
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.exceptions import JobValidationError
from app.schemas.chunk import DistilledRubricDocument, KnowledgeChunk
from app.services.embedding_service import EmbeddingService
from app.services.essay_grading.seed_normalizer import normalize_seed_item

logger = logging.getLogger(__name__)


class KnowledgeBaseService:
    """Manage storing, querying, and incrementally syncing knowledge chunks in PostgreSQL.

    Directly compatible with C# Backend schema (TuteClass.Domain.Entities.Ai.KnowledgeChunk).
    """

    def __init__(
        self, embedding_service: EmbeddingService, settings: Settings | None = None
    ) -> None:
        self.settings = settings or get_settings()
        self.dsn = self.settings.postgres_dsn
        self.embedding_service = embedding_service

    async def get_connection(self) -> asyncpg.Connection:
        """Initialize connection and register pgvector extension type."""
        conn = await asyncpg.connect(self.dsn, command_timeout=30.0)
        try:
            await register_vector(conn)
        except (asyncpg.PostgresError, OSError, ValueError):
            await conn.close()
            raise
        return conn

    @staticmethod
    def compute_sha256(text: str) -> str:
        """Compute SHA-256 hex digest for idempotency."""
        return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()

    async def ensure_unique_constraint(self, conn: asyncpg.Connection) -> None:
        """Require the index constraint installed by a Backend-owned migration.

        Raises:
            JobValidationError: The knowledge schema has not been migrated.
        """
        # The Backend migration installs a unique *index* (not a pg_constraint
        # row); a unique constraint is backed by the same kind of index, so
        # checking pg_index accepts both and is what ON CONFLICT needs.
        exists = await conn.fetchval(
            "SELECT EXISTS (SELECT 1 FROM pg_index i "
            "JOIN pg_attribute a ON a.attrelid = i.indrelid "
            "AND a.attnum = i.indkey[0] "
            "WHERE i.indrelid = 'knowledge_chunks'::regclass "
            "AND i.indisunique AND i.indisvalid AND i.indisready "
            "AND i.indnatts = 1 AND i.indpred IS NULL AND i.indexprs IS NULL "
            "AND a.attname = 'ContentHash')"
        )
        if not exists:
            raise JobValidationError(
                "Knowledge index requires the ContentHash unique constraint migration"
            )

    async def get_existing_content_hashes(self, conn: asyncpg.Connection) -> set[str]:
        """Fetch all existing ContentHash values currently indexed in the database."""
        rows = await conn.fetch(
            'SELECT "ContentHash" FROM knowledge_chunks WHERE "ContentHash" IS NOT NULL;'
        )
        return {r["ContentHash"] for r in rows}

    async def upsert_chunks(
        self,
        chunks: list[KnowledgeChunk],
        embeddings: list[list[float]],
        *,
        connection: asyncpg.Connection | None = None,
    ) -> int:
        """Upsert a list of chunks and their embedding vectors into knowledge_chunks.

        Args:
            chunks: List of KnowledgeChunk items to save.
            embeddings: Corresponding vectors in the configured dimension.
            connection: Caller-owned connection for atomic replacement. If omitted,
                this method owns and closes its connection.

        Returns:
            Number of successfully inserted or updated records.
        """
        if len(chunks) != len(embeddings):
            raise ValueError("Số lượng chunks và embeddings không khớp nhau.")

        if not chunks:
            return 0

        conn = connection if connection is not None else await self.get_connection()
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
                for chunk, embedding in zip(chunks, embeddings, strict=True):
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
            if connection is None:
                await conn.close()

    async def delete_chunks_by_question_id(
        self, conn: asyncpg.Connection, question_id: str
    ) -> int:
        """Delete all knowledge chunks associated with a specific question_id or doc_id from pgvector."""
        if not question_id:
            return 0

        result = await conn.execute(
            """
            DELETE FROM knowledge_chunks
            WHERE "Metadata"->>'questionId' = $1
               OR "Metadata"->>'docId' = $1
               OR "Metadata"->>'question_id' = $1
               OR "Metadata"->>'doc_id' = $1;
            """,
            str(question_id),
        )
        try:
            deleted_count = int(result.split()[-1])
        except (ValueError, IndexError) as error:
            raise JobValidationError("Invalid knowledge index delete result") from error
        logger.info(
            "Deleted %d existing chunks for question_id=%s from knowledge_chunks",
            deleted_count,
            question_id,
        )
        return deleted_count

    async def ingest_official_rubric(
        self,
        doc: DistilledRubricDocument,
    ) -> int:
        """Chunk, embed, and ingest/overwrite an official verified rubric into pgvector.

        The caller must authorize the official rubric. Embedding finishes before
        any deletion. Replacement is serialized per document and committed in one
        transaction, so a storage failure preserves the previous index.

        Raises:
            JobValidationError: Embeddings or knowledge schema are invalid.
            asyncpg.PostgresError: Storage failed; replacement is rolled back.
        """
        from app.services.essay_grading.chunking_service import ChunkingService

        doc_id = doc.id
        chunker = ChunkingService()
        chunks = chunker.chunk_rubric_document(doc)
        if not chunks:
            logger.warning("No chunks generated for question_id=%s", doc_id)
            return 0

        texts_to_embed = [chunk.embedding_text for chunk in chunks]
        embeddings = await self.embedding_service.embed_texts(
            texts_to_embed, input_type="document"
        )
        if len(embeddings) != len(chunks):
            raise JobValidationError(
                "Embedding batch size does not match knowledge chunks"
            )

        conn = await self.get_connection()
        try:
            async with conn.transaction():
                await self.ensure_unique_constraint(conn)
                await conn.execute("SELECT pg_advisory_xact_lock(hashtext($1))", doc_id)
                await self.delete_chunks_by_question_id(conn, doc_id)
                inserted_count = await self.upsert_chunks(
                    chunks, embeddings, connection=conn
                )
        finally:
            await conn.close()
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

        files = (
            [seed_path] if seed_path.is_file() else sorted(seed_path.rglob("*.json"))
        )

        for f in files:
            try:
                with open(f, encoding="utf-8") as fp:
                    data = json.load(fp)
            except (OSError, ValueError) as error:
                raise JobValidationError(f"Invalid seed rubric file {f}") from error
            items = data if isinstance(data, list) else [data]
            for item in items:
                if not isinstance(item, dict):
                    raise JobValidationError(f"Invalid seed rubric item in {f}")
                try:
                    all_docs.append(
                        DistilledRubricDocument(**normalize_seed_item(item))
                    )
                except (TypeError, ValidationError) as error:
                    item_id = item.get("id") or item.get("metadata", {}).get("id")
                    raise JobValidationError(
                        f"Invalid seed rubric item {item_id} in {f}: {error}"
                    ) from error

        id_counts = Counter(d.id for d in all_docs)
        duplicate_ids = sorted(i for i, n in id_counts.items() if n > 1)
        if duplicate_ids:
            logger.warning("Duplicate seed rubric ids: %s", ", ".join(duplicate_ids))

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
        is_force = (
            force_reindex
            if force_reindex is not None
            else self.settings.knowledge_base_force_reindex
        )
        chunks_to_embed: list[KnowledgeChunk] = []

        if is_force:
            logger.warning(
                "Force reindex is ENABLED. Re-embedding all %d chunks", len(all_chunks)
            )
            chunks_to_embed = all_chunks
        else:
            conn = await self.get_connection()
            try:
                await self.ensure_unique_constraint(conn)
                existing_hashes = await self.get_existing_content_hashes(conn)
                logger.info(
                    "Found %d existing content hashes in PostgreSQL",
                    len(existing_hashes),
                )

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
        texts_to_embed = [c.embedding_text for c in chunks_to_embed]
        embeddings = await self.embedding_service.embed_texts(
            texts_to_embed, input_type="document"
        )

        inserted = await self.upsert_chunks(chunks_to_embed, embeddings)
        logger.info("Successfully synced %d new chunks to PostgreSQL", inserted)
        return inserted
