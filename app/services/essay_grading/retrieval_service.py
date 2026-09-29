"""Hybrid Knowledge Retrieval Service for STEM Essay Grading.

Combines Vector Cosine Similarity (pgvector) + BM25/Lexical Search
governed by weights and thresholds configured in config/retrieval.yaml.
"""

from __future__ import annotations

import json
import logging
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any
import asyncpg
import yaml
from pgvector.asyncpg import register_vector
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.schemas.chunk import ChunkPayload
from app.services.embedding_service import EmbeddingService

logger = logging.getLogger(__name__)


class RubricCache:
    """In-memory LRU cache with TTL for reference rubrics to avoid redundant embeddings."""

    def __init__(self, maxsize: int = 128, ttl_seconds: float = 300.0) -> None:
        self._maxsize = maxsize
        self._ttl = ttl_seconds
        self._cache: OrderedDict[str, tuple[float, list[RetrievalResultItem]]] = OrderedDict()

    def get(self, key: str) -> list[RetrievalResultItem] | None:
        if key not in self._cache:
            return None
        created_at, val = self._cache[key]
        if time.time() - created_at > self._ttl:
            del self._cache[key]
            return None
        self._cache.move_to_end(key)
        return val

    def set(self, key: str, value: list[RetrievalResultItem]) -> None:
        if key in self._cache:
            del self._cache[key]
        elif len(self._cache) >= self._maxsize:
            self._cache.popitem(last=False)
        self._cache[key] = (time.time(), value)

    def clear(self) -> None:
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


class RetrievalResultItem(BaseModel):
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
        settings: Settings | None = None,
        embedding_service: EmbeddingService | None = None,
        config_path: str = "config/retrieval.yaml",
        cache_ttl_seconds: float = 300.0,
    ) -> None:
        self.settings = settings or get_settings()
        self.embedding_service = embedding_service or EmbeddingService(settings=self.settings)
        self.weights, self.budget = self._load_config(config_path)
        self._cache = RubricCache(maxsize=128, ttl_seconds=cache_ttl_seconds)

    @staticmethod
    def _load_config(path_str: str) -> tuple[RetrievalWeights, ContextBudgetConfig]:
        path = Path(path_str)
        if not path.exists():
            logger.warning("Config %s not found, using default weights", path_str)
            return RetrievalWeights(), ContextBudgetConfig()

        try:
            with open(path, "r", encoding="utf-8") as fp:
                data = yaml.safe_load(fp) or {}
                hybrid_cfg = data.get("hybrid_scoring", {})
                budget_cfg = data.get("context_budget", {})
                return RetrievalWeights(**hybrid_cfg), ContextBudgetConfig(**budget_cfg)
        except Exception as e:
            logger.error("Error loading %s: %s, using default weights", path_str, e)
            return RetrievalWeights(), ContextBudgetConfig()

    async def get_db_connection(self) -> asyncpg.Connection:
        """Get an asyncpg connection with vector support."""
        conn = await asyncpg.connect(self.settings.postgres_dsn)
        await register_vector(conn)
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
        if not query_text.strip():
            return []

        cache_key = f"{subject}:{grade}:{topic}:{doc_type}:{top_k}:{query_text.strip()}"
        cached_result = self._cache.get(cache_key)
        if cached_result is not None:
            logger.debug("Rubric cache HIT for query='%s'", cache_key)
            return cached_result

        query_vector = None
        try:
            query_vector = await self.embedding_service.embed_query(query_text)
        except Exception as e:
            logger.warning(
                "Embedding service unavailable/rate-limited (%s). Falling back to resilient PostgreSQL lexical search.",
                e,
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

        results_by_index: list[list[RetrievalResultItem] | None] = [None] * len(requests)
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
                logger.debug("Rubric cache HIT for batch item %d: query='%s'", idx, cache_key)
                results_by_index[idx] = cached_result
            else:
                uncached_indices.append(idx)
                uncached_texts.append(query_text)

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
                for u_idx, emb in enumerate(embeddings):
                    vectors_by_uncached_idx[u_idx] = emb
            except Exception as e:
                logger.warning(
                    "Batch embedding failed/rate-limited (%s). Falling back to resilient PostgreSQL lexical search for batch.",
                    e,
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
                LIMIT 20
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
            LIMIT $5;
            """
            rows = await conn.fetch(
                sql,
                query_vector,
                subject,
                grade,
                doc_type,
                top_k,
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
            LIMIT 50;
            """
            rows = await conn.fetch(
                sql,
                subject,
                grade,
                doc_type,
            )

        results: list[RetrievalResultItem] = []
        import re
        query_words = set(re.findall(r"\w+", query_text.lower()))

        for row in rows:
            meta_dict = row["Metadata"]
            if isinstance(meta_dict, str):
                try:
                    meta_dict = json.loads(meta_dict)
                except Exception:
                    continue

            try:
                payload = ChunkPayload(**meta_dict)
            except Exception:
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
            if topic and meta_dict.get("topic") and topic.lower() in str(meta_dict.get("topic")).lower():
                m_score += 0.1
            m_score = min(m_score, 1.0)

            final_score = (
                (self.weights.vector_weight * v_score if query_vector else 0.0)
                + self.weights.lexical_weight * l_score
                + self.weights.metadata_weight * m_score
            )

            results.append(
                RetrievalResultItem(
                    chunk_id=meta_dict.get("doc_id", str(row["Id"])),
                    doc_id=meta_dict.get("doc_id", ""),
                    chunk_type=row["DocType"],
                    final_score=round(final_score, 4),
                    vector_score=round(v_score, 4),
                    lexical_score=round(l_score, 4),
                    metadata_score=round(m_score, 4),
                    payload=payload,
                    raw_content=row["Content"],
                )
            )

        results.sort(key=lambda x: x.final_score, reverse=True)
        top_results = results[:top_k]
        
        if top_results:
            logger.info(
                "🎯 [RAG RETRIEVAL] Found %d matching rubrics for query='%s'",
                len(top_results),
                query_text[:80],
            )
            for idx, item in enumerate(top_results, start=1):
                logger.info(
                    "   ├─ Top %d: Chunk=%s (Type=%s) | Final=%.4f (Vec=%.4f, Lex=%.4f, Meta=%.4f) | %d checkpoints",
                    idx,
                    item.chunk_id,
                    item.chunk_type,
                    item.final_score,
                    item.vector_score,
                    item.lexical_score,
                    item.metadata_score,
                    len(item.payload.checkpoints) if item.payload.checkpoints else 0,
                )
        else:
            logger.warning("⚠️ [RAG RETRIEVAL] No matching rubrics found in Vector DB for query='%s'", query_text[:80])

        return top_results
