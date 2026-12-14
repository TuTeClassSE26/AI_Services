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
from collections.abc import Mapping, Sequence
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


_REQUIREMENT_OPENERS = (
    "nhận biết được",
    "thực hiện được",
    "giải thích được",
    "mô tả được",
    "biểu thị được",
    "vận dụng được",
    "biết vận dụng",
    "xác định được",
    "nắm vững được",
    "nắm được",
    "nắm vững",
    "hiểu được",
    "tính được",
    "biết được",
    "nhận biết",
    "thực hiện",
    "giải thích",
    "mô tả",
    "biểu thị",
    "xác định",
    "vận dụng",
)
_REQUIREMENT_STOPWORDS = frozenset(
    {
        "các",
        "của",
        "một",
        "trong",
        "và",
        "với",
        "vào",
        "việc",
        "cho",
        "từ",
        "đến",
        "bằng",
        "khi",
        "có",
        "để",
        "trên",
        "được",
        "này",
        "những",
        "sau",
        "hoặc",
        "theo",
        "về",
        "đây",
        "nào",
        "hai",
    }
)
_WORD_RE = re.compile(r"[0-9a-zà-ỹ]+", re.IGNORECASE)
_MIN_REQUIREMENT_HITS = 2


def tokenize_topic_filters(topic: str | None) -> list[str] | None:
    """Split a teacher topic string into filter tokens for Metadata.topic matching."""
    if topic is None:
        return None
    parts = [part.strip() for part in re.split(r"[,;]", topic) if part.strip()]
    return parts or None


def requirement_match_tokens(text: str | None) -> list[str]:
    """Keep content words, including short compounds such as tọa độ or vô hướng."""
    if text is None or not text.strip():
        return []
    lowered = text.strip().lower()
    for opener in sorted(_REQUIREMENT_OPENERS, key=len, reverse=True):
        if lowered.startswith(opener):
            lowered = lowered[len(opener) :].lstrip(" :.-")
            break
    tokens: list[str] = []
    seen: set[str] = set()
    for word in _WORD_RE.findall(lowered):
        if len(word) < 2 or word in _REQUIREMENT_STOPWORDS or word in seen:
            continue
        seen.add(word)
        tokens.append(word)
    return _expand_math_aliases(tokens)


def lesson_phrase_tokens(text: str | None) -> list[str]:
    """Tokens of the lesson phrase after the last colon.

    ``Thực hiện được các phép toán trên vectơ: tích của một số với vectơ``
    keeps ``tích`` and ``số``. The framing ``phép toán`` stays out of the
    same-lesson match. With no colon, the whole requirement is the phrase.
    """
    if text is None or not text.strip():
        return []
    stripped = text.strip()
    phrase = stripped
    if ":" in stripped:
        tail = stripped.rsplit(":", 1)[1].strip()
        if tail:
            phrase = tail
    return requirement_match_tokens(phrase)


def _expand_math_aliases(tokens: list[str]) -> list[str]:
    """Map common rephrasings onto the wording used in lesson titles."""
    found = set(tokens)
    extra: list[str] = []
    # "phép nhân vectơ với một số" is the lesson "tích của một vectơ với một số".
    # "nhân vô hướng" stays a dot product and must not gain the scalar-multiplication cue.
    if "nhân" in found and "hướng" not in found and "số" in found:
        extra.append("tích")
    if "nhân" in found and "hướng" in found:
        extra.append("tích")
    return tokens + [token for token in extra if token not in found]


def _title_words(text: str | None) -> set[str]:
    return set(_WORD_RE.findall((text or "").lower()))


def distinctive_subtopic_hits(
    topic: str | None,
    sub_topic: str | None,
    tokens: list[str],
) -> int:
    """Count requirement words that identify the lesson, not the shared chapter title."""
    if not tokens:
        return 0
    chapter_words = _title_words(topic)
    lesson_words = _title_words(sub_topic)
    return sum(
        1 for token in tokens if token in lesson_words and token not in chapter_words
    )


def title_matches_requirement(
    topic: str | None,
    sub_topic: str | None,
    tokens: list[str],
) -> bool:
    """A lesson matches when two content words hit its title and not merely the chapter."""
    if len(tokens) < _MIN_REQUIREMENT_HITS:
        return False
    return distinctive_subtopic_hits(topic, sub_topic, tokens) >= _MIN_REQUIREMENT_HITS


_TITLE_CHARS = (
    "0-9a-zàáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ"
)


def _padded_words_sql(expr: str) -> str:
    return (
        f"' ' || regexp_replace(lower({expr}), '[^{_TITLE_CHARS}]+', ' ', 'g') || ' '"
    )


def _topic_hit_count_sql(
    alias: str,
    tokens_param: str,
    whole_word_param: str,
    distinctive_param: str,
) -> str:
    """SQL count of filter tokens found in a chapter title or a lesson title."""
    topic_expr = f"coalesce({alias}.\"Metadata\"->>'topic','')"
    sub_expr = f"coalesce({alias}.\"Metadata\"->>'sub_topic','')"
    topic_words = _padded_words_sql(topic_expr)
    lesson_words = _padded_words_sql(sub_expr)
    either_words = _padded_words_sql(f"{topic_expr} || ' ' || {sub_expr}")
    like_token = "LIKE '% ' || lower(trim(tok.token)) || ' %'"
    return f"""(
                            SELECT count(*)::int
                            FROM unnest({tokens_param}::text[]) AS tok(token)
                            WHERE length(trim(tok.token)) > 0
                              AND (
                                CASE
                                  WHEN {distinctive_param}::boolean THEN
                                    (
                                      {lesson_words} {like_token}
                                      AND NOT ({topic_words} {like_token})
                                    )
                                  WHEN {whole_word_param}::boolean THEN
                                    ({either_words} {like_token})
                                  ELSE
                                    (
                                      {alias}."Metadata"->>'topic' ILIKE '%' || tok.token || '%'
                                      OR coalesce({alias}."Metadata"->>'sub_topic','') ILIKE '%' || tok.token || '%'
                                      OR tok.token ILIKE '%' || coalesce({alias}."Metadata"->>'topic', '') || '%'
                                      OR (
                                        length(coalesce({alias}."Metadata"->>'sub_topic','')) > 0
                                        AND tok.token ILIKE '%' || ({alias}."Metadata"->>'sub_topic') || '%'
                                      )
                                    )
                                END
                              )
                        )"""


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


def payload_is_usable(payload: ChunkPayload) -> bool:
    """Keep a chunk that can teach a method, a concept, or a common error."""
    if payload.checkpoints:
        return True
    if (payload.method_name or "").strip():
        return True
    if payload.core_concept.strip():
        return True
    return any(item.strip() for item in payload.common_pitfalls)


def map_retrieval_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    query_text: str,
    subject: str | None,
    query_vector: list[float] | None,
    weights: RetrievalWeights,
    top_k: int,
    topic: str | None = None,
) -> list[RetrievalResultItem]:
    """Turn database rows into ranked retrieval items.

    ``chunk_id`` is the Postgres row id. ``metadata.doc_id`` stays the parent
    problem id so two methods of one problem are not collapsed.
    """
    query_words = set(re.findall(r"\w+", query_text.lower()))
    candidates: list[RetrievalResultItem] = []
    for row in rows:
        meta_dict = row["Metadata"]
        if isinstance(meta_dict, str):
            try:
                meta_dict = json.loads(meta_dict)
            except json.JSONDecodeError:
                logger.warning("Invalid chunk JSON chunk_id=%s", row["Id"])
                continue
        if not isinstance(meta_dict, dict):
            logger.warning("Invalid chunk metadata chunk_id=%s", row["Id"])
            continue

        try:
            payload = ChunkPayload(**meta_dict)
        except (ValidationError, TypeError):
            logger.warning("Invalid chunk metadata chunk_id=%s", row["Id"])
            continue
        if not payload_is_usable(payload):
            continue

        vector_score = float(row["vec_score"])
        searchable_text = (
            f"{row['Content']} {payload.raw_problem} {payload.method_name} "
            f"{payload.final_answer}"
        ).lower()
        content_words = set(re.findall(r"\w+", searchable_text))
        overlap = query_words.intersection(content_words)
        lexical_score = len(overlap) / max(len(query_words), 1)
        metadata_score = 0.8
        if subject and row["Subject"] == subject:
            metadata_score += 0.1
        if topic and topic.lower() in (payload.topic or "").lower():
            metadata_score += 0.1
        metadata_score = min(metadata_score, 1.0)
        vector_weight = weights.vector_weight if query_vector else 0.0
        final_score = (
            vector_weight * vector_score
            + weights.lexical_weight * lexical_score
            + weights.metadata_weight * metadata_score
            + weights.source_quality_weight
            * (1.0 / max(payload.source_quality_rank, 1))
        )
        candidates.append(
            RetrievalResultItem(
                chunk_id=str(row["Id"]),
                doc_id=str(meta_dict.get("doc_id") or meta_dict.get("docId") or ""),
                chunk_type=row["DocType"],
                final_score=round(final_score, 4),
                vector_score=round(vector_score, 4),
                lexical_score=round(lexical_score, 4),
                metadata_score=round(metadata_score, 4),
                payload=payload,
                raw_content=row["Content"],
            )
        )

    ranked: list[RetrievalResultItem] = []
    seen_methods: set[str] = set()
    seen_content: set[str] = set()
    remaining = candidates
    while remaining and len(ranked) < top_k:

        def selection_score(item: RetrievalResultItem) -> float:
            method = item.payload.method_name or item.payload.method_id or ""
            content = " ".join(item.raw_content.lower().split())
            diversity = (
                weights.method_diversity_weight
                if method and method not in seen_methods
                else 0.0
            )
            penalty = (
                weights.duplicate_penalty_weight if content in seen_content else 0.0
            )
            return item.final_score + diversity - penalty

        best = max(remaining, key=selection_score)
        remaining.remove(best)
        ranked.append(best)
        seen_methods.add(best.payload.method_name or best.payload.method_id or "")
        seen_content.add(" ".join(best.raw_content.lower().split()))

    if ranked:
        logger.info("Rubric retrieval completed result_count=%d", len(ranked))
    return ranked


class RetrievalRequest(APIModel):
    """Validated batch retrieval inputs; accepts existing snake_case dictionaries."""

    query_text: str
    subject: str | None = None
    grade: int | None = None
    topic: str | None = None
    doc_type: str | None = None
    top_k: int = 3
    owner_teacher_id: str | None = None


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
        topic_tokens: list[str] | None = None,
        min_topic_hits: int = 1,
        whole_word_topic: bool = False,
        distinctive_subtopic: bool = False,
        chapter_titles: list[str] | None = None,
        question_type: str | None = None,
        owner_teacher_id: str | None = None,
    ) -> list[RetrievalResultItem]:
        """Search reference rubrics matching query text and metadata constraints.

        ``question_type`` ("essay" or "mcq") keeps only chunks of that kind;
        chunks seeded before the field existed count as "essay".

        Teacher-confirmed rubrics are private: a chunk with ``ownerTeacherId`` is
        returned only to that teacher (``owner_teacher_id``). Shared knowledge
        (seeds/SGK, no owner) is visible to everyone. Legacy teacher rubrics
        indexed before ownership existed have no owner and stay hidden from all
        until they are confirmed again.
        """
        if top_k <= 0:
            raise JobValidationError("top_k must be positive")
        if not query_text.strip():
            return []

        token_key = ",".join(topic_tokens or [])
        chapter_key = ",".join(chapter_titles or [])
        cache_key = (
            f"{subject}:{grade}:{topic}:{token_key}:{min_topic_hits}:"
            f"{whole_word_topic}:{distinctive_subtopic}:{chapter_key}:"
            f"{doc_type}:{question_type}:{owner_teacher_id}:{top_k}:{query_text.strip()}"
        )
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
                topic_tokens=topic_tokens,
                min_topic_hits=min_topic_hits,
                whole_word_topic=whole_word_topic,
                distinctive_subtopic=distinctive_subtopic,
                chapter_titles=chapter_titles,
                question_type=question_type,
                owner_teacher_id=owner_teacher_id,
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
        """Search several rubrics with one Voyage embedding request."""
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
            owner = req.get("owner_teacher_id")
            cache_key = (
                f"{subject}:{grade}:{topic}:{doc_type}:{owner}:{top_k}:{query_text}"
            )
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
                embeddings = await self.embedding_service.embed_texts(
                    uncached_texts,
                    input_type="query",
                )
                if len(embeddings) != len(uncached_texts):
                    raise RetryableJobError("Embedding batch size mismatch")
                for uncached_idx, embedding in enumerate(embeddings):
                    vectors_by_uncached_idx[uncached_idx] = embedding
            except RetryableJobError:
                logger.warning(
                    "Batch embedding unavailable; using lexical retrieval",
                )

        conn = await self.get_db_connection()
        try:
            for uncached_pos, original_idx in enumerate(uncached_indices):
                req = requests[original_idx]
                query_text = (req.get("query_text") or "").strip()
                subject = req.get("subject")
                grade = req.get("grade")
                topic = req.get("topic")
                doc_type = req.get("doc_type")
                top_k = req.get("top_k", 3)
                owner = req.get("owner_teacher_id")
                items = await self._retrieve_rubrics_with_vector(
                    conn=conn,
                    query_text=query_text,
                    query_vector=vectors_by_uncached_idx[uncached_pos],
                    subject=subject,
                    grade=grade,
                    topic=topic,
                    doc_type=doc_type,
                    top_k=top_k,
                    owner_teacher_id=owner,
                )
                cache_key = (
                    f"{subject}:{grade}:{topic}:{doc_type}:{owner}:{top_k}:{query_text}"
                )
                if items:
                    self._cache.set(cache_key, items)
                results_by_index[original_idx] = items
        finally:
            await conn.close()

        return [result if result is not None else [] for result in results_by_index]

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
        topic_tokens: list[str] | None = None,
        min_topic_hits: int = 1,
        whole_word_topic: bool = False,
        distinctive_subtopic: bool = False,
        chapter_titles: list[str] | None = None,
        question_type: str | None = None,
        owner_teacher_id: str | None = None,
    ) -> list[RetrievalResultItem]:
        """Run the topic-filtered hybrid query for one already embedded text."""
        if topic_tokens is None:
            topic_tokens = tokenize_topic_filters(topic)
        if not chapter_titles:
            chapter_titles = None
        if query_vector is not None:
            vector_topic_hits = _topic_hit_count_sql("kc", "$5", "$8", "$9")
            sql = f"""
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
                        AND (
                            $5::text[] IS NULL
                            OR {vector_topic_hits} >= $7
                        )
                        AND (
                            $10::text[] IS NULL
                            OR btrim(kc."Metadata"->>'topic') = ANY($10::text[])
                        )
                        AND (
                            $11::varchar IS NULL
                            OR COALESCE(kc."Metadata"->>'questionType', 'essay') = $11
                        )
                        AND (
                            CASE
                                WHEN kc."Metadata"->>'ownerTeacherId' IS NOT NULL
                                    THEN kc."Metadata"->>'ownerTeacherId' = $12::varchar
                                ELSE COALESCE(kc."Metadata"->'extra'->>'source_provider', '') <> 'TeacherOfficial'
                            END
                        )
                    ORDER BY kce."Embedding" <=> $1
                    LIMIT 40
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
                LIMIT $6;
                """
            rows = await conn.fetch(
                sql,
                query_vector,
                subject,
                grade,
                doc_type,
                topic_tokens,
                top_k,
                min_topic_hits,
                whole_word_topic,
                distinctive_subtopic,
                chapter_titles,
                question_type,
                owner_teacher_id,
            )
        else:
            lexical_topic_hits = _topic_hit_count_sql("kc", "$4", "$6", "$7")
            sql = f"""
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
                    AND (
                        $4::text[] IS NULL
                        OR {lexical_topic_hits} >= $5
                    )
                    AND (
                        $8::text[] IS NULL
                        OR btrim(kc."Metadata"->>'topic') = ANY($8::text[])
                    )
                    AND (
                        $9::varchar IS NULL
                        OR COALESCE(kc."Metadata"->>'questionType', 'essay') = $9
                    )
                    AND (
                        CASE
                            WHEN kc."Metadata"->>'ownerTeacherId' IS NOT NULL
                                THEN kc."Metadata"->>'ownerTeacherId' = $10::varchar
                            ELSE COALESCE(kc."Metadata"->'extra'->>'source_provider', '') <> 'TeacherOfficial'
                        END
                    )
                ORDER BY kc."Id"
                LIMIT 50;
                """
            rows = await conn.fetch(
                sql,
                subject,
                grade,
                doc_type,
                topic_tokens,
                min_topic_hits,
                whole_word_topic,
                distinctive_subtopic,
                chapter_titles,
                question_type,
                owner_teacher_id,
            )

        return map_retrieval_rows(
            rows,
            query_text=query_text,
            subject=subject,
            query_vector=query_vector,
            weights=self.weights,
            top_k=top_k,
            topic=topic,
        )
