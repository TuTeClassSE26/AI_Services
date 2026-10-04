"""Embedding Repository abstraction for Knowledge Chunks with dual-index support.

Stores chunk embeddings with model, version, dimension provenance,
preventing dimension mixing and enabling seamless vector migrations.
"""

import hashlib
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from app.schemas.essay_grading import (
    AllowedUsage,
    ChunkType,
    KnowledgeChunk,
    ReviewStatus,
)
from app.services.essay_grading_stages import EmbeddingVector

if TYPE_CHECKING:
    import asyncpg


@dataclass(frozen=True, slots=True)
class StoredChunkRecord:
    """Stored representation of a KnowledgeChunk alongside its embedding vector."""

    chunk: KnowledgeChunk
    vector: EmbeddingVector
    metadata: dict[str, Any]


class EmbeddingRepositoryProtocol(Protocol):
    """Abstract protocol for vector embedding storage (In-Memory, PostgreSQL/pgvector)."""

    @property
    def target_model(self) -> str:
        """Return the embedding model required by this repository."""
        ...

    @property
    def target_version(self) -> str:
        """Return the embedding version required by this repository."""
        ...

    @property
    def dimension(self) -> int:
        """Return the vector dimension required by this repository."""
        ...

    async def save_chunk(
        self,
        chunk: KnowledgeChunk,
        vector: EmbeddingVector,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Persist the chunk, embedding, and auxiliary metadata after vector validation."""
        ...

    async def get_chunk(self, chunk_id: str) -> StoredChunkRecord | None:
        """Return the stored chunk and vector, or None when absent."""
        ...

    async def list_chunks(
        self,
        subject: str | None = None,
        grade: int | None = None,
        problem_type: str | None = None,
    ) -> list[StoredChunkRecord]:
        """Return stored chunks matching optional metadata filters."""
        ...

    async def find_by_normalized_problem_hash(
        self, problem_hash: str
    ) -> list[StoredChunkRecord]:
        """Return chunks sharing the canonical problem hash."""
        ...

    async def find_by_normalized_solution_hash(
        self, solution_hash: str
    ) -> list[StoredChunkRecord]:
        """Return chunks sharing the canonical solution hash."""
        ...

    async def find_existing_hashes(
        self,
        problem_hashes: Sequence[str],
        solution_hashes: Sequence[str],
    ) -> tuple[dict[str, StoredChunkRecord], dict[str, StoredChunkRecord]]:
        """Batch lookup for existing problem and solution hashes to optimize deduplication."""
        ...

    async def find_existing_content_hashes(
        self,
        content_hashes: Sequence[str],
        embedding_version: str | None = None,
    ) -> dict[str, StoredChunkRecord]:
        """Batch lookup for existing content hashes to skip re-embedding."""
        ...

    async def delete_chunk(self, chunk_id: str) -> bool:
        """Delete the chunk and its associated embedding records."""
        ...

    async def bulk_save(
        self,
        chunks_with_vectors: Sequence[
            tuple[KnowledgeChunk, EmbeddingVector]
            | tuple[KnowledgeChunk, EmbeddingVector, dict[str, Any]]
        ],
    ) -> int:
        """Persist supplied chunks and vectors; return the number saved."""
        ...


class InMemoryEmbeddingRepository:
    """In-memory reference implementation of EmbeddingRepositoryProtocol with O(1) hash indexes."""

    def __init__(self, target_model: str, target_version: str, dimension: int) -> None:
        self._target_model = target_model
        self._target_version = target_version
        self._dimension = dimension
        self._records: dict[str, StoredChunkRecord] = {}
        # O(1) Hash Indexes to mirror PostgreSQL B-tree indexes
        self._problem_hash_index: dict[str, list[str]] = {}
        self._solution_hash_index: dict[str, list[str]] = {}

    @property
    def target_model(self) -> str:
        """Return the embedding model required by this repository."""
        return self._target_model

    @property
    def target_version(self) -> str:
        """Return the embedding version required by this repository."""
        return self._target_version

    @property
    def dimension(self) -> int:
        """Return the vector dimension required by this repository."""
        return self._dimension

    def _validate_vector_provenance(self, vector: EmbeddingVector) -> None:
        """Enforce strict embedding model, version, and dimension provenance."""
        if vector.model_name != self._target_model:
            raise ValueError(
                f"Embedding model mismatch: expected '{self._target_model}', got '{vector.model_name}'."
            )
        if vector.model_version != self._target_version:
            raise ValueError(
                f"Embedding version mismatch: expected '{self._target_version}', got '{vector.model_version}'."
            )
        if vector.dimension != self._dimension:
            raise ValueError(
                f"Embedding dimension mismatch: expected {self._dimension}, got {vector.dimension}."
            )

    async def save_chunk(
        self,
        chunk: KnowledgeChunk,
        vector: EmbeddingVector,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Store chunk and vector, updating fast lookup indexes."""
        self._validate_vector_provenance(vector)

        # Remove old index entries if overwriting
        if chunk.id in self._records:
            await self.delete_chunk(chunk.id)

        # Store record
        self._records[chunk.id] = StoredChunkRecord(
            chunk=chunk,
            vector=vector,
            metadata=metadata or {},
        )

        # Update O(1) hash indexes
        if chunk.normalized_problem_hash:
            self._problem_hash_index.setdefault(
                chunk.normalized_problem_hash, []
            ).append(chunk.id)
        if chunk.normalized_solution_hash:
            self._solution_hash_index.setdefault(
                chunk.normalized_solution_hash, []
            ).append(chunk.id)

    async def get_chunk(self, chunk_id: str) -> StoredChunkRecord | None:
        """Retrieve stored chunk record by ID."""
        return self._records.get(chunk_id)

    async def list_chunks(
        self,
        subject: str | None = None,
        grade: int | None = None,
        problem_type: str | None = None,
    ) -> list[StoredChunkRecord]:
        """List stored chunk records with optional metadata filtering."""
        results: list[StoredChunkRecord] = []
        for record in self._records.values():
            if subject and record.chunk.subject != subject:
                continue
            if grade and record.chunk.grade != grade:
                continue
            if problem_type and record.chunk.problem_type != problem_type:
                continue
            results.append(record)
        return results

    async def find_by_normalized_problem_hash(
        self, problem_hash: str
    ) -> list[StoredChunkRecord]:
        """O(1) lookup matching normalized problem hash."""
        chunk_ids = self._problem_hash_index.get(problem_hash, [])
        return [self._records[cid] for cid in chunk_ids if cid in self._records]

    async def find_by_normalized_solution_hash(
        self, solution_hash: str
    ) -> list[StoredChunkRecord]:
        """O(1) lookup matching normalized solution hash."""
        chunk_ids = self._solution_hash_index.get(solution_hash, [])
        return [self._records[cid] for cid in chunk_ids if cid in self._records]

    async def find_existing_hashes(
        self,
        problem_hashes: Sequence[str],
        solution_hashes: Sequence[str],
    ) -> tuple[dict[str, StoredChunkRecord], dict[str, StoredChunkRecord]]:
        """Batch lookup for existing problem and solution hashes."""
        found_probs: dict[str, StoredChunkRecord] = {}
        for ph in problem_hashes:
            cids = self._problem_hash_index.get(ph)
            if cids and cids[0] in self._records:
                found_probs[ph] = self._records[cids[0]]

        found_sols: dict[str, StoredChunkRecord] = {}
        for sh in solution_hashes:
            cids = self._solution_hash_index.get(sh)
            if cids and cids[0] in self._records:
                found_sols[sh] = self._records[cids[0]]

        return found_probs, found_sols

    async def find_existing_content_hashes(
        self,
        content_hashes: Sequence[str],
        embedding_version: str | None = None,
    ) -> dict[str, StoredChunkRecord]:
        """Lookup existing records by content_hash to skip re-embedding."""
        target_version = embedding_version or self._target_version
        found: dict[str, StoredChunkRecord] = {}
        for ch in content_hashes:
            if not ch:
                continue
            for rec in self._records.values():
                if (
                    rec.chunk.content_hash == ch
                    and rec.vector.model_version == target_version
                ):
                    found[ch] = rec
                    break
        return found

    async def delete_chunk(self, chunk_id: str) -> bool:
        """Remove a chunk and clean up index entries."""
        if chunk_id in self._records:
            rec = self._records.pop(chunk_id)
            if rec.chunk.normalized_problem_hash:
                ids = self._problem_hash_index.get(
                    rec.chunk.normalized_problem_hash, []
                )
                if chunk_id in ids:
                    ids.remove(chunk_id)
            if rec.chunk.normalized_solution_hash:
                ids = self._solution_hash_index.get(
                    rec.chunk.normalized_solution_hash, []
                )
                if chunk_id in ids:
                    ids.remove(chunk_id)
            return True
        return False

    async def bulk_save(
        self,
        chunks_with_vectors: Sequence[
            tuple[KnowledgeChunk, EmbeddingVector]
            | tuple[KnowledgeChunk, EmbeddingVector, dict[str, Any]]
        ],
    ) -> int:
        """Bulk save chunks with vector safety checks."""
        count = 0
        for item in chunks_with_vectors:
            if len(item) == 3:
                chunk, vector, meta = item
                await self.save_chunk(chunk, vector, metadata=meta)
            else:
                chunk, vector = item
                await self.save_chunk(chunk, vector)
            count += 1
        return count

    def count(self) -> int:
        """Return total number of stored chunks."""
        return len(self._records)


class PgVectorEmbeddingRepository:
    """Production PostgreSQL/pgvector implementation of EmbeddingRepositoryProtocol.

    Handles connection pooling, transactions, vector validation, composite indexing,
    and single-query batch hash lookups.
    """

    def __init__(
        self,
        connection_url: str,
        target_model: str,
        target_version: str,
        dimension: int,
        pool: "asyncpg.Pool | None" = None,
    ) -> None:
        self._connection_url = connection_url
        self._target_model = target_model
        self._target_version = target_version
        self._dimension = dimension
        self._pool = pool

    @property
    def target_model(self) -> str:
        """Return the embedding model required by this repository."""
        return self._target_model

    @property
    def target_version(self) -> str:
        """Return the embedding version required by this repository."""
        return self._target_version

    @property
    def dimension(self) -> int:
        """Return the vector dimension required by this repository."""
        return self._dimension

    async def get_pool(self) -> "asyncpg.Pool":
        """Lazily initialize and return the asyncpg connection pool with pgvector type registration."""
        if self._pool is None:
            import asyncpg
            from pgvector.asyncpg import register_vector

            async def init_connection(conn: asyncpg.Connection) -> None:
                await register_vector(conn)

            # asyncpg requires postgresql:// rather than postgresql+asyncpg://
            clean_url = self._connection_url.replace(
                "postgresql+asyncpg://", "postgresql://"
            )
            self._pool = await asyncpg.create_pool(
                dsn=clean_url,
                init=init_connection,
                min_size=1,
                max_size=10,
            )
        return self._pool

    def _validate_vector(self, vector: EmbeddingVector) -> None:
        if vector.model_name != self._target_model:
            raise ValueError(
                f"Model mismatch: expected {self._target_model}, got {vector.model_name}."
            )
        if vector.model_version != self._target_version:
            raise ValueError(
                f"Version mismatch: expected {self._target_version}, got {vector.model_version}."
            )
        if vector.dimension != self._dimension:
            raise ValueError(
                f"Dimension mismatch: expected {self._dimension}, got {vector.dimension}."
            )
        if len(vector.values) != self._dimension:
            raise ValueError(
                f"Vector length {len(vector.values)} does not match dimension {self._dimension}."
            )

    def _record_from_row(self, row: Any) -> StoredChunkRecord:
        # Extract values supporting both snake_case, lowercase, and PascalCase columns
        row_dict = dict(row)

        def get_val(key_pascal: str, key_snake: str, default: Any = None) -> Any:
            for k, v in row_dict.items():
                if k.lower() in (key_pascal.lower(), key_snake.lower()):
                    return v
            return default

        raw_meta = get_val("Metadata", "metadata", {})
        if isinstance(raw_meta, str):
            meta = json.loads(raw_meta)
        elif isinstance(raw_meta, dict):
            meta = raw_meta
        else:
            meta = {}

        raw_vec = get_val("Embedding", "embedding")
        if raw_vec is not None:
            if hasattr(raw_vec, "to_numpy"):
                vec_values = tuple(float(x) for x in raw_vec.to_numpy().tolist())
            elif hasattr(raw_vec, "to_list"):
                vec_values = tuple(float(x) for x in raw_vec.to_list())
            elif hasattr(raw_vec, "tolist"):
                vec_values = tuple(float(x) for x in raw_vec.tolist())
            elif isinstance(raw_vec, (list, tuple)):
                vec_values = tuple(float(x) for x in raw_vec)
            elif isinstance(raw_vec, str):
                # vector in string format '[0.01,0.01,...]'
                clean_vec_str = raw_vec.strip("[]() ")
                if clean_vec_str:
                    vec_values = tuple(
                        float(x.strip()) for x in clean_vec_str.split(",")
                    )
                else:
                    vec_values = tuple()
            else:
                try:
                    vec_values = tuple(float(x) for x in raw_vec)
                except (ValueError, TypeError):
                    vec_values = tuple()
        else:
            vec_values = tuple()

        # Prefer semantic chunk_key from metadata if stored, else fallback to database Id
        chunk_id = str(meta.get("chunk_key") or get_val("Id", "id"))
        content = str(get_val("Content", "content", ""))
        content_hash = str(get_val("ContentHash", "content_hash", ""))
        subject_raw = get_val("Subject", "subject", meta.get("subject"))
        if not subject_raw:
            raise ValueError(
                f"KnowledgeChunk {chunk_id} row is missing mandatory 'Subject'."
            )
        subject = str(subject_raw)

        grade_raw = get_val("Grade", "grade", meta.get("grade"))
        if grade_raw is None:
            raise ValueError(
                f"KnowledgeChunk {chunk_id} row is missing mandatory 'Grade'."
            )
        grade = int(grade_raw)

        doc_id_raw = meta.get("document_id") or get_val("DocumentId", "document_id")
        if not doc_id_raw:
            raise ValueError(
                f"KnowledgeChunk {chunk_id} row is missing mandatory 'document_id' in Metadata."
            )
        document_id = str(doc_id_raw)

        problem_type_raw = meta.get("problem_type") or get_val(
            "ProblemType", "problem_type"
        )
        if not problem_type_raw:
            raise ValueError(
                f"KnowledgeChunk {chunk_id} row is missing mandatory 'problem_type' in Metadata."
            )
        problem_type = str(problem_type_raw)

        doc_type_raw = get_val("DocType", "doc_type", meta.get("chunk_type"))
        if not doc_type_raw:
            raise ValueError(
                f"KnowledgeChunk {chunk_id} row is missing mandatory 'DocType'."
            )
        chunk_type = ChunkType(str(doc_type_raw))

        is_verified = bool(get_val("IsVerified", "is_verified", False))
        gov_status_str = str(
            get_val(
                "GovernanceStatus",
                "governance_status",
                meta.get("allowed_usage", AllowedUsage.UNKNOWN.value),
            )
        )
        review_status = (
            ReviewStatus.TEACHER_VERIFIED
            if is_verified
            else ReviewStatus(meta.get("review_status", ReviewStatus.UNREVIEWED.value))
        )

        try:
            allowed_usage = AllowedUsage(gov_status_str)
        except (ValueError, TypeError):
            allowed_usage = AllowedUsage.UNKNOWN

        chunk = KnowledgeChunk(
            id=chunk_id,
            document_id=document_id,
            parent_problem_id=meta.get("parent_problem_id"),
            subject=subject,
            grade=grade,
            curriculum=str(meta.get("curriculum", "standard")),
            chapter=meta.get("chapter"),
            lesson=meta.get("lesson"),
            topic=meta.get("topic"),
            problem_type=problem_type,
            method_name=meta.get("method_name"),
            chunk_type=chunk_type,
            content=content,
            embedding_text=str(meta.get("embedding_text", content)),
            content_hash=content_hash,
            normalized_problem_hash=meta.get("normalized_problem_hash"),
            normalized_solution_hash=meta.get("normalized_solution_hash"),
            embedding_model=str(meta.get("embedding_model", self._target_model)),
            embedding_version=str(meta.get("embedding_version", self._target_version)),
            quality_score=float(meta.get("quality_score", 1.0)),
            review_status=review_status,
            allowed_usage=allowed_usage,
        )

        vector = EmbeddingVector(
            values=vec_values,
            model_name=chunk.embedding_model or self._target_model,
            model_version=chunk.embedding_version or self._target_version,
            dimension=len(vec_values) if vec_values else self._dimension,
        )

        return StoredChunkRecord(chunk=chunk, vector=vector, metadata=meta)

    @staticmethod
    def _ensure_uuid(raw_id: str) -> uuid.UUID:
        """Convert a string id to a valid UUID (either parse directly or generate deterministic UUID v5)."""
        try:
            return uuid.UUID(str(raw_id))
        except (ValueError, TypeError):
            # Deterministic UUID based on string namespace
            return uuid.uuid5(uuid.NAMESPACE_DNS, str(raw_id))

    def _pack_metadata(
        self,
        chunk: KnowledgeChunk,
        vector: EmbeddingVector,
        custom_metadata: dict[str, Any] | None = None,
    ) -> str:
        """Pack all rich RAG metadata into JSONB for storage in backend schema."""
        meta = dict(custom_metadata or {})
        meta.update(
            {
                "chunk_key": chunk.id,
                "document_id": chunk.document_id,
                "parent_problem_id": chunk.parent_problem_id,
                "curriculum": chunk.curriculum,
                "chapter": chunk.chapter,
                "lesson": chunk.lesson,
                "topic": chunk.topic,
                "problem_type": chunk.problem_type,
                "method_name": chunk.method_name,
                "chunk_type": chunk.chunk_type.value,
                "embedding_text": chunk.embedding_text,
                "normalized_problem_hash": chunk.normalized_problem_hash,
                "normalized_solution_hash": chunk.normalized_solution_hash,
                "embedding_model": vector.model_name,
                "embedding_version": vector.model_version,
                "taxonomy_version": meta.get(
                    "taxonomy_version", "taxonomy-math-vn-v1.0"
                ),
                "quality_score": chunk.quality_score,
                "review_status": chunk.review_status.value,
                "allowed_usage": chunk.allowed_usage.value,
            }
        )
        return json.dumps(meta)

    async def save_chunk(
        self,
        chunk: KnowledgeChunk,
        vector: EmbeddingVector,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Upsert a single KnowledgeChunk into backend PostgreSQL schema."""
        self._validate_vector(vector)
        pool = await self.get_pool()

        # Aligns with backend schema: Id, Content, Embedding, ContentHash, RawTextHash, Metadata, DocType, Subject, Grade, IsVerified, GovernanceStatus
        sql = """
        INSERT INTO knowledge_chunks (
            "Id", "Content", "Embedding", "ContentHash", "RawTextHash",
            "Metadata", "DocType", "Subject", "Grade", "IsVerified",
            "GovernanceStatus", "CreatedAt", "UpdatedAt"
        ) VALUES (
            $1, $2, $3, $4, $5,
            $6::jsonb, $7, $8, $9, $10,
            $11, NOW(), NOW()
        )
        ON CONFLICT ("Id") DO UPDATE SET
            "Content" = EXCLUDED."Content",
            "Embedding" = EXCLUDED."Embedding",
            "ContentHash" = EXCLUDED."ContentHash",
            "RawTextHash" = EXCLUDED."RawTextHash",
            "Metadata" = EXCLUDED."Metadata",
            "DocType" = EXCLUDED."DocType",
            "Subject" = EXCLUDED."Subject",
            "Grade" = EXCLUDED."Grade",
            "IsVerified" = EXCLUDED."IsVerified",
            "GovernanceStatus" = EXCLUDED."GovernanceStatus",
            "UpdatedAt" = NOW();
        """
        import numpy as np

        vec_data = np.array(vector.values, dtype=np.float32)
        meta_json = self._pack_metadata(chunk, vector, metadata)
        is_verified = chunk.review_status == ReviewStatus.TEACHER_VERIFIED
        target_uuid = self._ensure_uuid(chunk.id)

        # RawTextHash contract: SHA256 of unnormalized raw content text
        raw_text_hash = (
            metadata.get("raw_text_hash") if metadata else None
        ) or hashlib.sha256(chunk.content.encode("utf-8")).hexdigest()

        async with pool.acquire() as conn:
            await conn.execute(
                sql,
                target_uuid,
                chunk.content,
                vec_data,
                chunk.content_hash,
                raw_text_hash,
                meta_json,
                chunk.chunk_type.value,
                chunk.subject,
                chunk.grade,
                is_verified,
                chunk.allowed_usage.value,
            )

    async def get_chunk(self, chunk_id: str) -> StoredChunkRecord | None:
        """Fetch chunk by ID."""
        pool = await self.get_pool()
        target_uuid = self._ensure_uuid(chunk_id)
        sql = 'SELECT * FROM knowledge_chunks WHERE "Id" = $1 OR "Metadata"->>\'chunk_key\' = $2 LIMIT 1;'
        async with pool.acquire() as conn:
            row = await conn.fetchrow(sql, target_uuid, str(chunk_id))
            if row:
                return self._record_from_row(row)
        return None

    async def list_chunks(
        self,
        subject: str | None = None,
        grade: int | None = None,
        problem_type: str | None = None,
    ) -> list[StoredChunkRecord]:
        """List chunks filtered by metadata."""
        pool = await self.get_pool()
        clauses: list[str] = []
        params: list[Any] = []
        idx = 1
        if subject is not None:
            clauses.append(f'"Subject" = ${idx}')
            params.append(subject)
            idx += 1
        if grade is not None:
            clauses.append(f'"Grade" = ${idx}')
            params.append(grade)
            idx += 1
        if problem_type is not None:
            clauses.append(f"(\"Metadata\"->>'problem_type' = ${idx})")
            params.append(problem_type)
            idx += 1

        where_clause = " WHERE " + " AND ".join(clauses) if clauses else ""
        sql = f'SELECT * FROM knowledge_chunks{where_clause} ORDER BY "CreatedAt" DESC;'

        async with pool.acquire() as conn:
            rows = await conn.fetch(sql, *params)
            return [self._record_from_row(r) for r in rows]

    async def find_by_normalized_problem_hash(
        self, problem_hash: str
    ) -> list[StoredChunkRecord]:
        """Find chunks matching normalized problem statement hash in Metadata."""
        pool = await self.get_pool()
        sql = """
        SELECT * FROM knowledge_chunks
        WHERE "RawTextHash" = $1 OR "Metadata"->>'normalized_problem_hash' = $1;
        """
        async with pool.acquire() as conn:
            rows = await conn.fetch(sql, problem_hash)
            return [self._record_from_row(r) for r in rows]

    async def find_by_normalized_solution_hash(
        self, solution_hash: str
    ) -> list[StoredChunkRecord]:
        """Find chunks matching normalized solution hash in Metadata."""
        pool = await self.get_pool()
        sql = """
        SELECT * FROM knowledge_chunks
        WHERE "Metadata"->>'normalized_solution_hash' = $1;
        """
        async with pool.acquire() as conn:
            rows = await conn.fetch(sql, solution_hash)
            return [self._record_from_row(r) for r in rows]

    async def find_existing_hashes(
        self,
        problem_hashes: Sequence[str],
        solution_hashes: Sequence[str],
    ) -> tuple[dict[str, StoredChunkRecord], dict[str, StoredChunkRecord]]:
        """Batch lookup for existing problem and solution hashes to optimize deduplication."""
        pool = await self.get_pool()
        probs_set = [h for h in problem_hashes if h]
        sols_set = [h for h in solution_hashes if h]

        found_probs: dict[str, StoredChunkRecord] = {}
        found_sols: dict[str, StoredChunkRecord] = {}

        if not probs_set and not sols_set:
            return found_probs, found_sols

        sql = """
        SELECT * FROM knowledge_chunks
        WHERE ("RawTextHash" = ANY($1::text[]))
           OR ("Metadata"->>'normalized_problem_hash' = ANY($1::text[]))
           OR ("Metadata"->>'normalized_solution_hash' = ANY($2::text[]));
        """
        async with pool.acquire() as conn:
            rows = await conn.fetch(sql, probs_set, sols_set)
            for row in rows:
                record = self._record_from_row(row)
                p_hash = record.chunk.normalized_problem_hash
                s_hash = record.chunk.normalized_solution_hash
                if p_hash and p_hash in probs_set and p_hash not in found_probs:
                    found_probs[p_hash] = record
                if s_hash and s_hash in sols_set and s_hash not in found_sols:
                    found_sols[s_hash] = record

        return found_probs, found_sols

    async def find_existing_content_hashes(
        self,
        content_hashes: Sequence[str],
        embedding_version: str | None = None,
    ) -> dict[str, StoredChunkRecord]:
        """Batch lookup for existing content hashes with matching embedding_version to skip re-embedding."""
        pool = await self.get_pool()
        hashes_list = [h for h in content_hashes if h]
        if not hashes_list:
            return {}

        target_version = embedding_version or self._target_version
        sql = """
        SELECT * FROM knowledge_chunks
        WHERE "ContentHash" = ANY($1::text[])
          AND ("Metadata"->>'embedding_version' = $2 OR "Metadata"->>'embedding_version' IS NULL);
        """
        found: dict[str, StoredChunkRecord] = {}
        async with pool.acquire() as conn:
            rows = await conn.fetch(sql, hashes_list, target_version)
            for row in rows:
                record = self._record_from_row(row)
                c_hash = record.chunk.content_hash
                if c_hash and c_hash not in found:
                    found[c_hash] = record

        return found

    async def delete_chunk(self, chunk_id: str) -> bool:
        """Remove a chunk from database."""
        pool = await self.get_pool()
        target_uuid = self._ensure_uuid(chunk_id)
        sql = 'DELETE FROM knowledge_chunks WHERE "Id" = $1 OR "Metadata"->>\'chunk_key\' = $2;'
        async with pool.acquire() as conn:
            result = await conn.execute(sql, target_uuid, str(chunk_id))
            return "DELETE" in result and result != "DELETE 0"

    async def bulk_save(
        self,
        chunks_with_vectors: Sequence[
            tuple[KnowledgeChunk, EmbeddingVector]
            | tuple[KnowledgeChunk, EmbeddingVector, dict[str, Any]]
        ],
    ) -> int:
        """Transactional bulk upsert of knowledge chunks into backend PostgreSQL schema."""
        if not chunks_with_vectors:
            return 0

        for item in chunks_with_vectors:
            vec = item[1]
            self._validate_vector(vec)

        pool = await self.get_pool()
        import numpy as np

        sql = """
        INSERT INTO knowledge_chunks (
            "Id", "Content", "Embedding", "ContentHash", "RawTextHash",
            "Metadata", "DocType", "Subject", "Grade", "IsVerified",
            "GovernanceStatus", "CreatedAt", "UpdatedAt"
        ) VALUES (
            $1, $2, $3, $4, $5,
            $6::jsonb, $7, $8, $9, $10,
            $11, NOW(), NOW()
        )
        ON CONFLICT ("Id") DO UPDATE SET
            "Content" = EXCLUDED."Content",
            "Embedding" = EXCLUDED."Embedding",
            "ContentHash" = EXCLUDED."ContentHash",
            "RawTextHash" = EXCLUDED."RawTextHash",
            "Metadata" = EXCLUDED."Metadata",
            "DocType" = EXCLUDED."DocType",
            "Subject" = EXCLUDED."Subject",
            "Grade" = EXCLUDED."Grade",
            "IsVerified" = EXCLUDED."IsVerified",
            "GovernanceStatus" = EXCLUDED."GovernanceStatus",
            "UpdatedAt" = NOW();
        """

        async with pool.acquire() as conn:
            async with conn.transaction():
                for item in chunks_with_vectors:
                    if len(item) == 3:
                        chunk, vec, custom_meta = item
                    else:
                        chunk, vec = item
                        custom_meta = None

                    vec_data = np.array(vec.values, dtype=np.float32)
                    meta_json = self._pack_metadata(chunk, vec, custom_meta)
                    is_verified = chunk.review_status == ReviewStatus.TEACHER_VERIFIED
                    target_uuid = self._ensure_uuid(chunk.id)
                    raw_text_hash = (
                        custom_meta.get("raw_text_hash") if custom_meta else None
                    ) or hashlib.sha256(chunk.content.encode("utf-8")).hexdigest()

                    await conn.execute(
                        sql,
                        target_uuid,
                        chunk.content,
                        vec_data,
                        chunk.content_hash,
                        raw_text_hash,
                        meta_json,
                        chunk.chunk_type.value,
                        chunk.subject,
                        chunk.grade,
                        is_verified,
                        chunk.allowed_usage.value,
                    )
        return len(chunks_with_vectors)

    async def count(self) -> int:
        """Return total number of stored chunks."""
        pool = await self.get_pool()
        sql = "SELECT COUNT(*) FROM knowledge_chunks;"
        async with pool.acquire() as conn:
            val = await conn.fetchval(sql)
            return int(val or 0)


# Default in-memory alias for backwards compatibility
EmbeddingRepository = InMemoryEmbeddingRepository


def create_embedding_repository(
    settings: Any,
    force_in_memory: bool = False,
) -> EmbeddingRepositoryProtocol:
    """Factory creating appropriate EmbeddingRepository based on runtime settings.

    - If force_in_memory=True or postgres_dsn is empty: InMemoryEmbeddingRepository.
    - If postgres_dsn is provided and not forced: PgVectorEmbeddingRepository.
    """
    postgres_dsn = getattr(settings, "postgres_dsn", "")
    target_model = getattr(settings, "embedding_model", "voyage-4")
    target_version = getattr(settings, "embedding_version", "embed-v1")
    dimension = int(getattr(settings, "embedding_dimension", 1024))

    if force_in_memory or not postgres_dsn:
        return InMemoryEmbeddingRepository(
            target_model=target_model,
            target_version=target_version,
            dimension=dimension,
        )

    return PgVectorEmbeddingRepository(
        connection_url=postgres_dsn,
        target_model=target_model,
        target_version=target_version,
        dimension=dimension,
    )
