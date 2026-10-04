"""Hybrid Knowledge Retrieval Service for STEM Essay Grading.

Combines Vector Cosine Similarity (pgvector) + lexical token overlap
governed by weights and thresholds configured in config/retrieval.yaml.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any

import asyncpg
import yaml
from pgvector.asyncpg import register_vector
from pydantic import BaseModel, ValidationError

from app.core.config import Settings, get_settings
from app.core.exceptions import JobValidationError, RetryableJobError
from app.schemas.chunk import ChunkPayload
from app.schemas.common import APIModel
from app.services.embedding_service import EmbeddingService

logger = logging.getLogger(__name__)


class RubricCache:
    """In-memory LRU cache with TTL for reference rubrics to avoid redundant embeddings."""

    def __init__(self, maxsize: int = 128, ttl_seconds: float = 300.0) -> None:
        self._maxsize = maxsize
        self._ttl = ttl_seconds
        self._cache: OrderedDict[str, tuple[float, list[RetrievalResultItem]]] = (
            OrderedDict()
        )

    def get(self, key: str) -> list[RetrievalResultItem] | None:
        """Return an unexpired entry and refresh its LRU position."""
        if key not in self._cache:
            return None
        created_at, val = self._cache[key]
        if time.time() - created_at > self._ttl:
            del self._cache[key]
            return None
        self._cache.move_to_end(key)
        return val

    def set(self, key: str, value: list[RetrievalResultItem]) -> None:
        """Store an entry, evicting the oldest when capacity is reached."""
        if key in self._cache:
            del self._cache[key]
        elif len(self._cache) >= self._maxsize:
            self._cache.popitem(last=False)
        self._cache[key] = (time.time(), value)

    def clear(self) -> None:
        """Invalidate all cached rubrics."""
        self._cache.clear()


class RetrievalWeights(BaseModel):
    """Trọng số kết hợp Hybrid Search từ retrieval.yaml."""

    metadata_weight: float = 0.25
    lexical_weight: float = 0.25
    vector_weight: float = 0.35
    source_quality_weight: float = 0.10
    method_diversity_weight: float = 0.10
    duplicate_penalty_weight: float = 0.20


class ContextBudgetConfig(BaseModel):
    """Ngân sách context cho prompt LLM từ retrieval.yaml."""

    max_tokens: int = 2500
    method_ratio: float = 0.40
    worked_example_ratio: float = 0.40
    common_error_ratio: float = 0.20


class RetrievalRequest(APIModel):
    """Validated batch retrieval inputs; accepts existing snake_case dictionaries."""

    query_text: str
    subject: str | None = None
    grade: int | None = None
    topic: str | None = None
    doc_type: str | None = None
    top_k: int = 3


class RetrievalResultItem(APIModel):
    """Một kết quả trả về từ Retrieval Engine kèm điểm số phân rã để audit."""

    chunk_id: str
    doc_id: str
    chunk_type: str
    final_score: float
    vector_score: float
    lexical_score: float
    metadata_score: float
    payload: ChunkPayload
    raw_content: str


class HybridRetrievalService:
    """Execute hybrid retrieval combining Vector Cosine Similarity and Lexical search."""

    def __init__(
        self,
        embedding_service: EmbeddingService,
        settings: Settings | None = None,
        config_path: str = "config/retrieval.yaml",
        cache_ttl_seconds: float = 300.0,
    ) -> None:
        self.settings = settings or get_settings()
        self.embedding_service = embedding_service
        self.weights, self.budget = self._load_config(config_path)
        self._cache = RubricCache(maxsize=128, ttl_seconds=cache_ttl_seconds)

    @staticmethod
    def _load_config(path_str: str) -> tuple[RetrievalWeights, ContextBudgetConfig]:
        path = Path(path_str)
        if not path.exists():
            logger.warning("Config %s not found, using default weights", path_str)
            return RetrievalWeights(), ContextBudgetConfig()

        try:
            with open(path, encoding="utf-8") as fp:
                data = yaml.safe_load(fp) or {}
                hybrid_cfg = data.get("hybrid_scoring", {})
                budget_cfg = data.get("context_budget", {})
                return RetrievalWeights(**hybrid_cfg), ContextBudgetConfig(**budget_cfg)
        except (
            OSError,
            yaml.YAMLError,
            ValidationError,
            TypeError,
            AttributeError,
        ) as error:
            raise JobValidationError("Invalid retrieval configuration") from error

    async def get_db_connection(self) -> asyncpg.Connection:
        """Get an asyncpg connection with vector support."""
        conn = await asyncpg.connect(self.settings.postgres_dsn, command_timeout=30.0)
        try:
            await register_vector(conn)
        except (asyncpg.PostgresError, OSError, ValueError):
            await conn.close()
            raise
        return conn

    async def retrieve_reference_rubrics(
        self,
        query_text: str,
        subject: str | None = None,
        grade: int | None = None,
        topic: str | None = None,
        doc_type: str | None = None,
        top_k: int = 3,
    ) -> list[RetrievalResultItem]:
        """Search reference rubrics matching query text and metadata constraints."""
        if top_k <= 0:
            raise JobValidationError("top_k must be positive")
        if not query_text.strip():
            return []

        cache_key = f"{subject}:{grade}:{topic}:{doc_type}:{top_k}:{query_text.strip()}"
        cached_result = self._cache.get(cache_key)
        if cached_result is not None:
            logger.debug("Rubric cache hit")
            return cached_result

        query_vector = None
        try:
            query_vector = await self.embedding_service.embed_query(query_text)
        except RetryableJobError:
            logger.warning(
                "Embedding unavailable; using lexical retrieval",
            )

        conn = await self.get_db_connection()
        try:
            top_results = await self._retrieve_rubrics_with_vector(
                conn=conn,
                query_text=query_text,
                query_vector=query_vector,
                subject=subject,
                grade=grade,
                topic=topic,
                doc_type=doc_type,
                top_k=top_k,
            )
            if top_results:
                self._cache.set(cache_key, top_results)
            return top_results
        finally:
            await conn.close()

    async def retrieve_reference_rubrics_batch(
        self,
        requests: list[dict[str, Any]],
    ) -> list[list[RetrievalResultItem]]:
        """Batch search reference rubrics for multiple queries in a SINGLE Voyage embedding request."""
        if not requests:
            return []

        requests = [
            RetrievalRequest.model_validate(request).model_dump(by_alias=False)
            for request in requests
        ]
        if any(request["top_k"] <= 0 for request in requests):
            raise JobValidationError("top_k must be positive")

        results_by_index: list[list[RetrievalResultItem] | None] = [None] * len(
            requests
        )
        uncached_indices: list[int] = []
        uncached_texts: list[str] = []

        # 1. Check cache for each request
        for idx, req in enumerate(requests):
            query_text = (req.get("query_text") or "").strip()
            if not query_text:
                results_by_index[idx] = []
                continue

            subject = req.get("subject")
            grade = req.get("grade")
            topic = req.get("topic")
            doc_type = req.get("doc_type")
            top_k = req.get("top_k", 3)

            cache_key = f"{subject}:{grade}:{topic}:{doc_type}:{top_k}:{query_text}"
            cached_result = self._cache.get(cache_key)
            if cached_result is not None:
                logger.debug("Rubric cache hit batch_index=%d", idx)
                results_by_index[idx] = cached_result
            else:
                uncached_indices.append(idx)
                uncached_texts.append(query_text)

        if not uncached_indices:
            return [result or [] for result in results_by_index]

        # 2. Batch embed all uncached queries in ONE Voyage AI HTTP call!
        vectors_by_uncached_idx: list[list[float] | None] = [None] * len(uncached_texts)
        if uncached_texts:
            try:
                logger.info(
                    "⚡ [BATCH EMBEDDING] Requesting Voyage AI embeddings for %d batch queries in 1 API call...",
                    len(uncached_texts),
                )
                embeddings = await self.embedding_service.embed_texts(
                    uncached_texts,
                    input_type="query",
                )
                if len(embeddings) != len(uncached_texts):
                    raise RetryableJobError("Embedding batch size mismatch")
                for u_idx, emb in enumerate(embeddings):
                    vectors_by_uncached_idx[u_idx] = emb
            except RetryableJobError:
                logger.warning(
                    "Batch embedding unavailable; using lexical retrieval",
                )

        # 3. Query pgvector / lexical search for each item
        conn = await self.get_db_connection()
        try:
            for u_pos, original_idx in enumerate(uncached_indices):
                req = requests[original_idx]
                query_text = (req.get("query_text") or "").strip()
                subject = req.get("subject")
                grade = req.get("grade")
                topic = req.get("topic")
                doc_type = req.get("doc_type")
                top_k = req.get("top_k", 3)

                query_vector = vectors_by_uncached_idx[u_pos]

                items = await self._retrieve_rubrics_with_vector(
                    conn=conn,
                    query_text=query_text,
                    query_vector=query_vector,
                    subject=subject,
                    grade=grade,
                    topic=topic,
                    doc_type=doc_type,
                    top_k=top_k,
                )
                cache_key = f"{subject}:{grade}:{topic}:{doc_type}:{top_k}:{query_text}"
                if items:
                    self._cache.set(cache_key, items)
                results_by_index[original_idx] = items
        finally:
            await conn.close()

        return [res if res is not None else [] for res in results_by_index]

    async def _retrieve_rubrics_with_vector(
        self,
        conn: asyncpg.Connection,
        query_text: str,
        query_vector: list[float] | None,
        subject: str | None,
        grade: int | None,
        topic: str | None,
        doc_type: str | None,
        top_k: int,
    ) -> list[RetrievalResultItem]:
        """Internal SQL execution and hybrid scoring given a pre-computed query vector."""
        if query_vector is not None:
            sql = """
            WITH vector_matches AS (
                SELECT
                    kc."Id",
                    kc."Content",
                    kc."DocType",
                    kc."Subject",
                    kc."Grade",
                    kc."Metadata",
                    kc."ContentHash",
                    1 - (kce."Embedding" <=> $1) AS vec_score
                FROM knowledge_chunks kc
                INNER JOIN knowledge_chunk_embeddings kce
                    ON kc."Id" = kce."KnowledgeChunkId"
                WHERE 1=1
                    AND ($2::varchar IS NULL OR kc."Subject" = $2)
                    AND ($3::integer IS NULL OR kc."Grade" = $3)
                    AND ($4::varchar IS NULL OR kc."DocType" = $4)
                ORDER BY kce."Embedding" <=> $1
                LIMIT 50
            )
            SELECT
                "Id",
                "Content",
                "DocType",
                "Subject",
                "Grade",
                "Metadata",
                vec_score
            FROM vector_matches
            ORDER BY vec_score DESC
            LIMIT 50;
            """
            rows = await conn.fetch(
                sql,
                query_vector,
                subject,
                grade,
                doc_type,
            )
        else:
            sql = """
            SELECT
                kc."Id",
                kc."Content",
                kc."DocType",
                kc."Subject",
                kc."Grade",
                kc."Metadata",
                0.0 AS vec_score
            FROM knowledge_chunks kc
            WHERE kc."DocType" IN ('PARENT_DOC', 'CHILD_METHOD')
                AND ($1::varchar IS NULL OR kc."Subject" = $1)
                AND ($2::integer IS NULL OR kc."Grade" = $2)
                AND ($3::varchar IS NULL OR kc."DocType" = $3)
            ORDER BY kc."Id"
            LIMIT 50;
            """
            rows = await conn.fetch(
                sql,
                subject,
                grade,
                doc_type,
            )

        results: list[RetrievalResultItem] = []
        query_words = set(re.findall(r"\w+", query_text.lower()))

        for row in rows:
            meta_dict = row["Metadata"]
            if isinstance(meta_dict, str):
                try:
                    meta_dict = json.loads(meta_dict)
                except json.JSONDecodeError:
                    logger.warning("Invalid chunk JSON chunk_id=%s", row["Id"])
                    continue

            try:
                payload = ChunkPayload(**meta_dict)
            except (ValidationError, TypeError):
                logger.warning("Invalid chunk metadata chunk_id=%s", row["Id"])
                continue

            if not payload.checkpoints:
                continue

            v_score = float(row["vec_score"])

            searchable_text = f"{row['Content']} {payload.raw_problem} {payload.method_name} {payload.final_answer}".lower()
            content_words = set(re.findall(r"\w+", searchable_text))
            intersection = query_words.intersection(content_words)
            l_score = len(intersection) / max(len(query_words), 1)

            m_score = 0.8
            if subject and row["Subject"] == subject:
                m_score += 0.1
            if topic and topic.lower() in payload.topic.lower():
                m_score += 0.1
            m_score = min(m_score, 1.0)

            final_score = (
                (self.weights.vector_weight * v_score if query_vector else 0.0)
                + self.weights.lexical_weight * l_score
                + self.weights.metadata_weight * m_score
                + self.weights.source_quality_weight
                * (1.0 / max(payload.source_quality_rank, 1))
            )

            results.append(
                RetrievalResultItem(
                    chunk_id=str(row["Id"]),
                    doc_id=payload.doc_id,
                    chunk_type=row["DocType"],
                    final_score=round(final_score, 4),
                    vector_score=round(v_score, 4),
                    lexical_score=round(l_score, 4),
                    metadata_score=round(m_score, 4),
                    payload=payload,
                    raw_content=row["Content"],
                )
            )

        # Greedy reranking rewards distinct methods and penalizes repeated content.
        top_results: list[RetrievalResultItem] = []
        seen_methods: set[str] = set()
        seen_content: set[str] = set()
        while results and len(top_results) < top_k:

            def selection_score(item: RetrievalResultItem) -> float:
                method = item.payload.method_name or item.payload.method_id or ""
                content = " ".join(item.raw_content.lower().split())
                return (
                    item.final_score
                    + (
                        self.weights.method_diversity_weight
                        if method and method not in seen_methods
                        else 0.0
                    )
                    - (
                        self.weights.duplicate_penalty_weight
                        if content in seen_content
                        else 0.0
                    )
                )

            best = max(results, key=selection_score)
            results.remove(best)
            top_results.append(best)
            seen_methods.add(best.payload.method_name or best.payload.method_id or "")
            seen_content.add(" ".join(best.raw_content.lower().split()))

        logger.info("Rubric retrieval completed result_count=%d", len(top_results))
        return top_results
