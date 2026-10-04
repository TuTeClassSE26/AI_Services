"""Knowledge Ingestion Service for AI Essay Grading & RAG Pipeline.

Responsible for:
1. Parsing raw structured knowledge items.
2. Normalizing text and formulas.
3. Generating dual hashes (content_hash, normalized_problem_hash, normalized_solution_hash).
4. Generating structured embedding_text.
5. Quality Gate validation and License check.
6. Embedding and Indexing into EmbeddingRepository.
"""

import hashlib
import re
import time
from typing import Any, Protocol

from app.core.config import Settings
from app.retrieval.audit_log import IngestionAuditLogger
from app.retrieval.embedding_repository import EmbeddingRepository
from app.retrieval.quality_gate import KnowledgeQualityGate
from app.retrieval.semantic_chunk_parser import SemanticChunkParser
from app.retrieval.taxonomy_resolver import MathTaxonomyResolver
from app.schemas.essay_grading import (
    ChunkType,
    KnowledgeChunk,
    KnowledgeDocument,
)
from app.services.essay_grading_stages import (
    DuplicateItemRecord,
    EmbeddingVector,
    IngestReport,
    RejectedItemRecord,
)


class EmbeddingClientProtocol(Protocol):
    """Abstract interface for embedding generation."""

    async def embed_single(self, text: str) -> list[float]:
        """Return one vector in the configured model dimension."""
        ...

    async def embed_many(self, texts: list[str]) -> list[list[float]]:
        """Return vectors in input order; propagate typed provider failures."""
        ...


class KnowledgeIngestService:
    """Orchestrates parsing, semantic chunking, quality gate checks, embedding, and storage."""

    def __init__(
        self,
        settings: Settings,
        quality_gate: KnowledgeQualityGate,
        embedding_repo: EmbeddingRepository,
        embedding_client: EmbeddingClientProtocol | None = None,
        chunk_parser: SemanticChunkParser | None = None,
        audit_logger: IngestionAuditLogger | None = None,
        taxonomy_resolver: MathTaxonomyResolver | None = None,
    ) -> None:
        self._settings = settings
        self._quality_gate = quality_gate
        self._embedding_repo = embedding_repo
        self._embedding_client = embedding_client
        self._chunk_parser = chunk_parser or SemanticChunkParser()
        self._audit_logger = audit_logger
        self._taxonomy_resolver = taxonomy_resolver or MathTaxonomyResolver()

    def normalize_text(self, text: str) -> str:
        """Standardize spaces, punctuation, and Unicode symbols for consistent hashing."""
        if not text:
            return ""
        # Normalize whitespace
        text = re.sub(r"\s+", " ", text).strip()
        # Normalize common math symbols
        text = text.replace("−", "-").replace("×", "*").replace("÷", "/")
        text = text.replace("²", "^2").replace("³", "^3")
        return text

    def compute_hash(self, text: str) -> str:
        """Compute SHA256 hex digest of normalized string."""
        normalized = self.normalize_text(text).lower()
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    def build_embedding_text(
        self,
        subject: str,
        grade: int,
        topic: str | None,
        problem_type: str,
        method_name: str | None,
        chunk_type: ChunkType,
        core_content: str,
        solution_steps: list[str] | None = None,
        final_answer: str | None = None,
        applicable_conditions: str | None = None,
        error_code: str | None = None,
        bad_step_example: str | None = None,
    ) -> str:
        """Generate high-density semantic text for vector search across diverse chunk types."""
        parts: list[str] = [f"Môn {subject} lớp {grade}"]
        if topic:
            parts.append(f"Chủ đề: {topic}")
        parts.append(f"Dạng bài: {problem_type}")
        if method_name:
            parts.append(f"Phương pháp: {method_name}")
        parts.append(f"Loại: {chunk_type.value}")

        if chunk_type == ChunkType.WORKED_EXAMPLE:
            if core_content:
                parts.append(f"Đề bài: {self.normalize_text(core_content)}")
            if solution_steps:
                steps_str = " -> ".join(self.normalize_text(s) for s in solution_steps)
                parts.append(f"Các bước giải: {steps_str}")
            if final_answer:
                parts.append(f"Đáp án: {self.normalize_text(final_answer)}")
        elif chunk_type == ChunkType.METHOD:
            if applicable_conditions:
                parts.append(
                    f"Điều kiện áp dụng: {self.normalize_text(applicable_conditions)}"
                )
            if solution_steps:
                steps_str = " -> ".join(self.normalize_text(s) for s in solution_steps)
                parts.append(f"Quy trình thực hiện: {steps_str}")
            if core_content:
                parts.append(
                    f"Nội dung phương pháp: {self.normalize_text(core_content)}"
                )
        elif chunk_type == ChunkType.COMMON_ERROR:
            if error_code:
                parts.append(f"Mã lỗi: {error_code}")
            if bad_step_example:
                parts.append(
                    f"Bước sai phổ biến: {self.normalize_text(bad_step_example)}"
                )
            if core_content:
                parts.append(
                    f"Phân tích lỗi sai và cách sửa: {self.normalize_text(core_content)}"
                )
        else:
            parts.append(f"Nội dung: {self.normalize_text(core_content)}")

        return " | ".join(parts)

    def parse_raw_item_to_chunk(
        self,
        document: KnowledgeDocument,
        raw_item: dict[str, Any],
    ) -> tuple[KnowledgeChunk, dict[str, Any]]:
        """Transform a raw extracted dictionary item into a versioned KnowledgeChunk with hashes.

        Validates mandatory fields (subject, grade, problem_type) rather than silently inventing defaults.
        """
        chunk_id = str(
            raw_item.get("id") or f"{document.id}_chunk_{raw_item.get('index', 0)}"
        )

        # Subject & Grade resolution: item > document.metadata > deduce from document title > fallback
        doc_meta = getattr(document, "metadata", {}) or {}
        subject_raw = raw_item.get("subject") or doc_meta.get("subject")
        if not subject_raw:
            # Check document title or default to Toán if documented as math
            if (
                "Toán" in document.title
                or "Đại số" in document.title
                or "Hình học" in document.title
            ):
                subject_raw = "Toán"
            else:
                raise ValueError(
                    f"Missing mandatory field 'subject' in chunk {chunk_id}."
                )
        subject = str(subject_raw).strip()

        grade_raw = (
            raw_item.get("grade")
            if raw_item.get("grade") is not None
            else doc_meta.get("grade")
        )
        if grade_raw is None:
            # Check if grade is in document title e.g. "10", "11", "12"
            grade_match = re.search(r"\b(1[0-2]|[1-9])\b", document.title)
            if grade_match:
                grade_raw = int(grade_match.group(1))
            else:
                raise ValueError(
                    f"Missing mandatory field 'grade' in chunk {chunk_id}."
                )
        try:
            grade = int(grade_raw)
        except (ValueError, TypeError) as exc:
            raise ValueError(
                f"Invalid 'grade' value {grade_raw} in chunk {chunk_id}."
            ) from exc

        chunk_type = ChunkType(raw_item.get("chunk_type", ChunkType.WORKED_EXAMPLE))
        method_name = raw_item.get("method_name")

        problem_type_raw = (
            raw_item.get("problem_type")
            or doc_meta.get("problem_type")
            or (
                f"Phương pháp: {method_name}"
                if chunk_type == ChunkType.METHOD and method_name
                else None
            )
        )

        # Resolve topic & problem_type against canonical taxonomy
        is_tax_valid, resolved_topic, resolved_problem_type, tax_errors = (
            self._taxonomy_resolver.resolve(
                subject=subject,
                grade=grade,
                topic=raw_item.get("topic") or doc_meta.get("topic"),
                problem_type=problem_type_raw,
                method_name=method_name,
            )
        )
        if not is_tax_valid or not resolved_problem_type:
            raise ValueError(
                f"Taxonomy validation failed in chunk {chunk_id}: {'; '.join(tax_errors)}"
            )

        problem_type = resolved_problem_type
        topic = resolved_topic
        curriculum = str(raw_item.get("curriculum", "standard"))
        chapter = raw_item.get("chapter")
        lesson = raw_item.get("lesson")
        method_name = raw_item.get("method_name")
        chunk_type = ChunkType(raw_item.get("chunk_type", ChunkType.WORKED_EXAMPLE))

        content = str(raw_item.get("content", ""))
        problem_statement = str(
            raw_item.get("problem_statement") or raw_item.get("problem", "")
        )
        solution_content = str(raw_item.get("solution") or content)

        raw_source_text = content or (problem_statement + "\n" + solution_content)
        raw_text_hash = hashlib.sha256(raw_source_text.encode("utf-8")).hexdigest()

        content_hash = self.compute_hash(
            content or (problem_statement + " " + solution_content)
        )
        prob_hash = self.compute_hash(problem_statement) if problem_statement else None
        sol_hash = self.compute_hash(solution_content) if solution_content else None

        solution_steps = raw_item.get("solution_steps") or raw_item.get("steps")
        final_answer = raw_item.get("final_answer")
        applicable_conditions = raw_item.get("applicable_conditions")
        error_code = raw_item.get("error_code")
        bad_step_example = raw_item.get("bad_step_example")

        embedding_text = self.build_embedding_text(
            subject=subject,
            grade=grade,
            topic=topic,
            problem_type=problem_type,
            method_name=method_name,
            chunk_type=chunk_type,
            core_content=problem_statement or content,
            solution_steps=solution_steps,
            final_answer=final_answer,
            applicable_conditions=applicable_conditions,
            error_code=error_code,
            bad_step_example=bad_step_example,
        )

        chunk = KnowledgeChunk(
            id=chunk_id,
            document_id=document.id,
            parent_problem_id=raw_item.get("parent_problem_id"),
            subject=subject,
            grade=grade,
            curriculum=curriculum,
            chapter=chapter,
            lesson=lesson,
            topic=topic,
            problem_type=problem_type,
            method_name=method_name,
            chunk_type=chunk_type,
            content=content or (problem_statement + "\n" + solution_content),
            embedding_text=embedding_text,
            content_hash=content_hash,
            normalized_problem_hash=prob_hash,
            normalized_solution_hash=sol_hash,
            embedding_model=self._settings.embedding_model,
            embedding_version=self._settings.embedding_version,
            quality_score=float(raw_item.get("quality_score", 1.0)),
            review_status=document.review_status,
            allowed_usage=document.allowed_usage,
        )

        # Enrich raw_item with parsed components and raw_text_hash
        enriched_raw_item = dict(raw_item)
        enriched_raw_item["raw_text_hash"] = raw_text_hash
        if problem_statement and "problem_statement" not in enriched_raw_item:
            enriched_raw_item["problem_statement"] = problem_statement
        if (
            solution_content
            and "solution" not in enriched_raw_item
            and "solution_steps" not in enriched_raw_item
        ):
            enriched_raw_item["solution"] = solution_content

        return chunk, enriched_raw_item

    def parse_raw_text(self, raw_text: str) -> list[dict[str, Any]]:
        """Parse raw text (JSON string, YAML or structured sections) into raw item dictionaries."""
        return self._chunk_parser.parse(raw_text)

    async def ingest_with_report(
        self,
        document: KnowledgeDocument,
        raw_items: list[dict[str, Any]] | str,
    ) -> IngestReport:
        """Validate document, chunk, run Quality Gate, embed, and index accepted chunks.

        Returns comprehensive IngestReport including accepted, rejected, and duplicate audit items.
        """
        start_time = time.perf_counter()

        # 1. Evaluate document against Quality Gate
        doc_qg = self._quality_gate.evaluate_document(document)
        if not doc_qg.is_passed:
            raise ValueError(
                f"KnowledgeDocument {document.id} failed Quality Gate: {', '.join(doc_qg.violations)}"
            )

        items_list: list[dict[str, Any]]
        if isinstance(raw_items, str):
            items_list = self.parse_raw_text(raw_items)
        else:
            items_list = raw_items

        accepted_chunks: list[KnowledgeChunk] = []
        rejected_items: list[RejectedItemRecord] = []
        duplicate_items: list[DuplicateItemRecord] = []

        # Parse & Quality Gate evaluate items
        parsed_candidates: list[tuple[KnowledgeChunk, dict[str, Any]]] = []
        for raw_item in items_list:
            try:
                chunk, raw_meta = self.parse_raw_item_to_chunk(document, raw_item)
            except ValueError as val_err:
                rejected_items.append(
                    RejectedItemRecord(
                        item_id=str(
                            raw_item.get("id")
                            or f"{document.id}_chunk_{raw_item.get('index', 0)}"
                        ),
                        chunk_type=str(raw_item.get("chunk_type", "UNKNOWN")),
                        violations=(str(val_err),),
                        raw_content_preview=str(raw_item.get("content", ""))[:200],
                        metadata={"raw_meta": raw_item},
                    )
                )
                continue

            # Quality Gate validation
            chunk_qg = self._quality_gate.evaluate_chunk(chunk, document, raw_meta)
            if not chunk_qg.is_passed:
                rejected_items.append(
                    RejectedItemRecord(
                        item_id=chunk.id,
                        chunk_type=chunk.chunk_type.value,
                        violations=tuple(chunk_qg.violations),
                        raw_content_preview=chunk.content[:200],
                        metadata={"raw_meta": raw_meta},
                    )
                )
                continue

            # Propagate QualityGate quality_score into the chunk
            chunk = chunk.model_copy(update={"quality_score": chunk_qg.quality_score})
            parsed_candidates.append((chunk, raw_meta))

        # 2. Batch Deduplication Lookup (Single Query to eliminate N+1 problem)
        prob_hashes_to_check = [
            c[0].normalized_problem_hash
            for c in parsed_candidates
            if c[0].normalized_problem_hash
        ]
        sol_hashes_to_check = [
            c[0].normalized_solution_hash
            for c in parsed_candidates
            if c[0].normalized_solution_hash
        ]

        existing_probs, existing_sols = await self._embedding_repo.find_existing_hashes(
            prob_hashes_to_check, sol_hashes_to_check
        )

        seen_composite_keys: dict[str, str | None] = (
            {}
        )  # composite_key -> parent_problem_id
        seen_problem_hashes: dict[str, str] = {}  # hash -> canonical_parent_id
        valid_candidate_pairs: list[tuple[KnowledgeChunk, dict[str, Any]]] = []

        for chunk, raw_meta in parsed_candidates:
            # Composite deduplication check: (problem_hash + solution_hash + method_name + problem_type)
            # Avoids falsely dropping distinct questions that happen to have short identical solutions (e.g., "$x = 2$")
            if chunk.normalized_problem_hash and chunk.normalized_solution_hash:
                composite_key = f"{chunk.normalized_problem_hash}:{chunk.normalized_solution_hash}:{chunk.method_name or ''}:{chunk.problem_type}"
                if composite_key in seen_composite_keys:
                    duplicate_items.append(
                        DuplicateItemRecord(
                            item_id=chunk.id,
                            reason="DUPLICATE_COMPOSITE_KEY",
                            matching_hash=composite_key,
                            canonical_parent_id=seen_composite_keys[composite_key],
                        )
                    )
                    continue

                # Check if exact problem + solution pair already exists in DB
                sol_hash = chunk.normalized_solution_hash
                if (
                    sol_hash in existing_sols
                    and existing_sols[sol_hash].chunk.normalized_problem_hash
                    == chunk.normalized_problem_hash
                ):
                    duplicate_items.append(
                        DuplicateItemRecord(
                            item_id=chunk.id,
                            reason="DUPLICATE_COMPOSITE_KEY",
                            matching_hash=composite_key,
                            canonical_parent_id=existing_sols[
                                sol_hash
                            ].chunk.parent_problem_id,
                        )
                    )
                    continue

                seen_composite_keys[composite_key] = chunk.parent_problem_id

            # Problem hash linking -> link to existing parent_problem_id
            if chunk.normalized_problem_hash and chunk.parent_problem_id:
                prob_hash = chunk.normalized_problem_hash
                if prob_hash in seen_problem_hashes:
                    chunk = chunk.model_copy(
                        update={"parent_problem_id": seen_problem_hashes[prob_hash]}
                    )
                elif prob_hash in existing_probs:
                    canonical_parent_id = existing_probs[
                        prob_hash
                    ].chunk.parent_problem_id
                    if canonical_parent_id:
                        chunk = chunk.model_copy(
                            update={"parent_problem_id": canonical_parent_id}
                        )
                        seen_problem_hashes[prob_hash] = canonical_parent_id
                else:
                    seen_problem_hashes[prob_hash] = chunk.parent_problem_id or ""

            valid_candidate_pairs.append((chunk, raw_meta))

        # 3. Batch Embedding Generation with Reuse of Existing Vectors & Fail-Fast Guardrail
        if valid_candidate_pairs:
            content_hashes_to_check = [
                pair[0].content_hash for pair in valid_candidate_pairs
            ]
            existing_content_recs: dict[str, Any] = {}
            if hasattr(self._embedding_repo, "find_existing_content_hashes"):
                existing_content_recs = (
                    await self._embedding_repo.find_existing_content_hashes(
                        content_hashes_to_check,
                        embedding_version=self._settings.embedding_version,
                    )
                )

            # Separate items needing new embeddings vs reusable
            needed_texts: list[str] = []
            needed_indices: list[int] = []
            vectors_list: list[tuple[float, ...] | None] = [None] * len(
                valid_candidate_pairs
            )

            for idx, pair in enumerate(valid_candidate_pairs):
                c_hash = pair[0].content_hash
                if c_hash in existing_content_recs:
                    # Reuse existing vector without invoking API
                    vectors_list[idx] = existing_content_recs[c_hash].vector.values
                else:
                    needed_texts.append(pair[0].embedding_text)
                    needed_indices.append(idx)

            if needed_texts:
                if self._embedding_client:
                    if hasattr(self._embedding_client, "embed_many"):
                        raw_vecs = await self._embedding_client.embed_many(needed_texts)
                        if len(raw_vecs) != len(needed_texts):
                            raise ValueError(
                                f"Embedding client returned {len(raw_vecs)} vectors for {len(needed_texts)} texts."
                            )
                        for target_idx, raw_v in zip(
                            needed_indices, raw_vecs, strict=True
                        ):
                            vectors_list[target_idx] = tuple(raw_v)
                    else:
                        for target_idx, text in zip(
                            needed_indices, needed_texts, strict=True
                        ):
                            raw_v = await self._embedding_client.embed_single(text)
                            vectors_list[target_idx] = tuple(raw_v)
                else:
                    if not getattr(self._settings, "allow_mock_embedding", False):
                        raise RuntimeError(
                            "Embedding client is missing and allow_mock_embedding is False. "
                            "Cannot generate embeddings in production mode."
                        )
                    # Deterministic pseudo-embedding for testing/local offline execution
                    for target_idx, text in zip(
                        needed_indices, needed_texts, strict=True
                    ):
                        seed = int(
                            hashlib.md5(text.encode("utf-8")).hexdigest()[:8], 16
                        )
                        dim = self._settings.embedding_dimension
                        vec = tuple(
                            float(((seed * (i + 1)) % 1000) / 1000.0)
                            for i in range(dim)
                        )
                        vectors_list[target_idx] = vec

            # 4. Strict Dimension Validation & Transactional Bulk Save
            chunks_to_bulk_save: list[
                tuple[KnowledgeChunk, EmbeddingVector, dict[str, Any]]
            ] = []
            for (candidate_chunk, raw_meta), vec_values in zip(
                valid_candidate_pairs, vectors_list, strict=True
            ):
                if vec_values is None:
                    continue
                if len(vec_values) != self._settings.embedding_dimension:
                    raise ValueError(
                        f"Vector length {len(vec_values)} does not match settings dimension {self._settings.embedding_dimension}."
                    )
                embedding_vector = EmbeddingVector(
                    values=vec_values,
                    model_name=self._settings.embedding_model,
                    model_version=self._settings.embedding_version,
                    dimension=self._settings.embedding_dimension,
                )
                chunks_to_bulk_save.append(
                    (candidate_chunk, embedding_vector, raw_meta)
                )
                accepted_chunks.append(candidate_chunk)

            await self._embedding_repo.bulk_save(chunks_to_bulk_save)

        elapsed_ms = (time.perf_counter() - start_time) * 1000.0

        report = IngestReport(
            document_id=document.id,
            accepted_chunks=tuple(accepted_chunks),
            rejected_items=tuple(rejected_items),
            duplicate_items=tuple(duplicate_items),
            total_parsed=len(items_list),
            total_indexed=len(accepted_chunks),
            execution_time_ms=elapsed_ms,
        )

        if self._audit_logger:
            self._audit_logger.log_report(report)

        return report

    async def ingest_document(
        self,
        document: KnowledgeDocument,
        raw_items: list[dict[str, Any]] | str,
    ) -> list[KnowledgeChunk]:
        """Backward-compatible ingest entrypoint returning list of accepted chunks."""
        report = await self.ingest_with_report(document, raw_items)
        return list(report.accepted_chunks)
