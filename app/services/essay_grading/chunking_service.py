"""Hierarchical Semantic Chunking Service for STEM Distilled Rubrics."""

import logging

from app.schemas.chunk import (
    ChunkPayload,
    DistilledRubricDocument,
    KnowledgeChunk,
    SolutionMethod,
)

logger = logging.getLogger(__name__)


class ChunkingService:
    """Service for parsing, synthesizing context, and splitting rubric documents.

    Implements hierarchical 2-tier semantic splitting into:
    - Parent Chunk (Problem level overview)
    - Child Chunks (Method level step-by-step checkpoints)
    """

    @staticmethod
    def _format_topic_label(topic: str) -> str:
        """Format topic label cleanly avoiding redundant prefixes like 'Chuyên đề: Chương 1'."""
        topic_clean = topic.strip()
        if topic_clean.lower().startswith(("chương", "chuyên đề", "chủ đề")):
            return topic_clean
        return f"Chương/Chủ đề: {topic_clean}"

    @staticmethod
    def _format_sub_topic_label(sub_topic: str | None) -> str | None:
        """Format sub-topic/lesson label cleanly."""
        if not sub_topic:
            return None
        sub_clean = sub_topic.strip()
        if sub_clean.lower().startswith(("bài", "dạng bài", "chủ đề")):
            return sub_clean
        return f"Bài học: {sub_clean}"

    @staticmethod
    def format_options(options: dict[str, str]) -> str:
        """Render MCQ options as one line: 'A. ...; B. ...'."""
        return "; ".join(f"{key}. {text}" for key, text in options.items())

    @staticmethod
    def is_mcq(doc: DistilledRubricDocument) -> bool:
        """Return whether the seed item is a multiple-choice question."""
        return doc.metadata.question_type == "mcq"

    def synthesize_parent_embedding_text(self, doc: DistilledRubricDocument) -> str:
        """Synthesize rich context embedding text for the Parent Document."""
        meta = doc.metadata
        rubric = doc.distilled_rubric

        parts = [
            f"Môn học: {meta.subject} {meta.grade}",
            self._format_topic_label(meta.topic),
        ]
        sub_label = self._format_sub_topic_label(meta.sub_topic)
        if sub_label:
            parts.append(sub_label)

        if self.is_mcq(doc):
            # Essay text below must stay unchanged: ContentHash is its SHA-256,
            # so any change re-embeds every existing essay chunk.
            parts.append("Dạng câu: Trắc nghiệm")
            parts.append(f"Đề bài: {doc.raw_data.raw_problem}")
            if doc.raw_data.options:
                parts.append(f"Phương án: {self.format_options(doc.raw_data.options)}")
            parts.append(f"Ý tưởng cốt lõi: {rubric.core_concept}")
            parts.append(f"Đáp án: {rubric.final_answer}")
            if rubric.explanation:
                parts.append(f"Giải thích: {rubric.explanation}")
            return " | ".join(parts)

        parts.extend(
            [
                f"Đề bài: {doc.raw_data.raw_problem}",
                f"Ý tưởng cốt lõi: {rubric.core_concept}",
                f"Đáp số: {rubric.final_answer}",
            ]
        )

        if rubric.strategy_steps:
            strategy_summary = " -> ".join(rubric.strategy_steps)
            parts.append(f"Chiến lược giải: {strategy_summary}")

        return " | ".join(parts)

    def synthesize_child_embedding_text(
        self, doc: DistilledRubricDocument, method: SolutionMethod
    ) -> str:
        """Synthesize contextual embedding text for a Child Method Chunk."""
        meta = doc.metadata

        parts = [
            f"Môn học: {meta.subject} {meta.grade}",
            self._format_topic_label(meta.topic),
            f"Đề bài: {doc.raw_data.raw_problem}",
            f"Phương pháp: {method.method_name}",
        ]

        step_descriptions = [
            f"Bước {cp.step_order} ({cp.name}): {cp.expected_outcome}"
            for cp in method.checkpoints
        ]
        if step_descriptions:
            parts.append(f"Các mốc biến đổi: {'; '.join(step_descriptions)}")

        parts.append(f"Đáp số: {doc.distilled_rubric.final_answer}")

        return " | ".join(parts)

    def synthesize_search_text(
        self, doc: DistilledRubricDocument, method_name: str = ""
    ) -> str:
        """Synthesize lexical text optimized for BM25 full-text matching."""
        keywords_str = " ".join(doc.search_context.keywords)
        components = [
            f"{doc.metadata.subject} {doc.metadata.grade}",
            doc.metadata.topic,
            doc.metadata.sub_topic or "",
            keywords_str,
            doc.raw_data.raw_problem,
            self.format_options(doc.raw_data.options),
            method_name,
            doc.distilled_rubric.final_answer,
        ]
        return " ".join([c for c in components if c]).strip()

    def split_document(self, doc: DistilledRubricDocument) -> list[KnowledgeChunk]:
        """Split a single DistilledRubricDocument into 1 Parent and N Child Chunks."""
        chunks: list[KnowledgeChunk] = []

        # 1. Parent Chunk
        parent_embedding_text = self.synthesize_parent_embedding_text(doc)
        parent_search_text = self.synthesize_search_text(doc)

        # PARENT_DOC: Chỉ dùng checkpoints của phương pháp chính (is_primary=True)
        # CHILD_METHOD chunks sẽ lưu chi tiết từng phương pháp riêng.
        primary_method = next(
            (m for m in doc.distilled_rubric.methods if m.is_primary),
            doc.distilled_rubric.methods[0] if doc.distilled_rubric.methods else None,
        )
        parent_checkpoints = primary_method.checkpoints if primary_method else []

        parent_payload = ChunkPayload(
            doc_id=doc.id,
            chunk_type="PARENT_DOC",
            subject=doc.metadata.subject,
            grade=doc.metadata.grade,
            topic=doc.metadata.topic,
            sub_topic=doc.metadata.sub_topic,
            difficulty_level=doc.metadata.difficulty_level,
            method_id=None,
            method_name=None,
            core_concept=doc.distilled_rubric.core_concept,
            final_answer=doc.distilled_rubric.final_answer,
            raw_problem=doc.raw_data.raw_problem,
            checkpoints=parent_checkpoints,
            strategy_steps=doc.distilled_rubric.strategy_steps,
            common_pitfalls=doc.distilled_rubric.common_pitfalls,
            owner_teacher_id=doc.metadata.owner_teacher_id,
            keywords=doc.search_context.keywords,
            source_quality_rank=doc.metadata.source_quality_rank,
            question_type=doc.metadata.question_type,
            options=doc.raw_data.options,
            correct_option=doc.distilled_rubric.correct_option,
            explanation=doc.distilled_rubric.explanation,
            extra={
                "strategy_steps": doc.distilled_rubric.strategy_steps,
                "source_url": doc.metadata.source_url,
                "source_provider": doc.metadata.source_provider,
                "source_type": doc.metadata.source_type,
            },
        )

        chunks.append(
            KnowledgeChunk(
                chunk_id=f"{doc.id}_PARENT",
                doc_id=doc.id,
                chunk_type="PARENT_DOC",
                embedding_text=parent_embedding_text,
                search_text=parent_search_text,
                payload=parent_payload,
            )
        )

        # 2. Child Chunks
        for method in doc.distilled_rubric.methods:
            child_embedding_text = self.synthesize_child_embedding_text(doc, method)
            child_search_text = self.synthesize_search_text(doc, method.method_name)

            child_payload = ChunkPayload(
                doc_id=doc.id,
                chunk_type="CHILD_METHOD",
                subject=doc.metadata.subject,
                grade=doc.metadata.grade,
                topic=doc.metadata.topic,
                sub_topic=doc.metadata.sub_topic,
                difficulty_level=doc.metadata.difficulty_level,
                method_id=method.method_id,
                method_name=method.method_name,
                core_concept=doc.distilled_rubric.core_concept,
                final_answer=doc.distilled_rubric.final_answer,
                raw_problem=doc.raw_data.raw_problem,
                checkpoints=method.checkpoints,
                strategy_steps=doc.distilled_rubric.strategy_steps,
                common_pitfalls=doc.distilled_rubric.common_pitfalls,
                owner_teacher_id=doc.metadata.owner_teacher_id,
                keywords=doc.search_context.keywords,
                source_quality_rank=doc.metadata.source_quality_rank,
                question_type=doc.metadata.question_type,
                options=doc.raw_data.options,
                correct_option=doc.distilled_rubric.correct_option,
                explanation=doc.distilled_rubric.explanation,
                extra={
                    "source_url": doc.metadata.source_url,
                    "source_provider": doc.metadata.source_provider,
                },
            )

            chunks.append(
                KnowledgeChunk(
                    chunk_id=f"{doc.id}_{method.method_id}",
                    doc_id=doc.id,
                    chunk_type="CHILD_METHOD",
                    embedding_text=child_embedding_text,
                    search_text=child_search_text,
                    payload=child_payload,
                )
            )

        logger.debug(
            "Chunked document %s into %d chunks (1 Parent, %d Children)",
            doc.id,
            len(chunks),
            len(doc.distilled_rubric.methods),
        )
        return chunks

    def chunk_rubric_document(
        self, doc_or_docs: DistilledRubricDocument | list[DistilledRubricDocument]
    ) -> list[KnowledgeChunk]:
        """Alias method for chunking one or multiple DistilledRubricDocument instances."""
        if isinstance(doc_or_docs, list):
            return self.split_documents(doc_or_docs)
        return self.split_document(doc_or_docs)

    def split_documents(
        self, docs: list[DistilledRubricDocument]
    ) -> list[KnowledgeChunk]:
        """Split a sequence of DistilledRubricDocument instances."""
        all_chunks: list[KnowledgeChunk] = []
        for doc in docs:
            all_chunks.extend(self.split_document(doc))
        return all_chunks
