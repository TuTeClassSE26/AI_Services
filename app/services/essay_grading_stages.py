"""Stable stage protocol boundaries for AI Essay Grading & RAG Pipeline.

Provider-specific implementations (e.g. SymPy, Voyage, OpenAI, PostgreSQL)
must implement these protocols. Business logic must not import LLM SDKs
or provider details directly.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from pydantic import Field

from app.schemas.common import APIModel
from app.schemas.essay_grading import (
    EssayGradingResult,
    GradingAuditTrace,
    KnowledgeChunk,
    KnowledgeDocument,
    ReferenceKnowledge,
    ReviewRiskLevel,
    StepEvaluation,
    StudentWorkExtraction,
)
from app.schemas.exam_imports import StructuredQuestion

# ==========================================
# 1. INTERMEDIATE VALUE TYPES & DTOs
# ==========================================


class QueryClassification(APIModel):
    """Output from question/query classification before metadata filtering."""

    subject: str = Field(min_length=1)
    grade: int = Field(ge=1, le=12)
    curriculum: str = "standard"
    chapter: str | None = None
    topic: str | None = None
    problem_type: str = Field(min_length=1)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    suggested_method_tags: list[str] = Field(default_factory=list)


@dataclass(frozen=True, slots=True)
class QualityGateResult:
    """Decision output produced by the Knowledge Quality Gate."""

    is_passed: bool
    quality_score: float
    violations: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RejectedItemRecord:
    """Details of an item/chunk rejected during ingestion for auditing and debugging."""

    item_id: str
    chunk_type: str
    violations: tuple[str, ...]
    raw_content_preview: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class DuplicateItemRecord:
    """Details of a skipped duplicate item during ingestion."""

    item_id: str
    reason: str  # e.g., "DUPLICATE_SOLUTION_HASH"
    matching_hash: str
    canonical_parent_id: str | None = None


@dataclass(frozen=True, slots=True)
class IngestReport:
    """Comprehensive audit report returned by knowledge ingestion."""

    document_id: str
    accepted_chunks: tuple[KnowledgeChunk, ...]
    rejected_items: tuple[RejectedItemRecord, ...] = ()
    duplicate_items: tuple[DuplicateItemRecord, ...] = ()
    total_parsed: int = 0
    total_indexed: int = 0
    execution_time_ms: float = 0.0
    run_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


@dataclass(frozen=True, slots=True)
class RetrievalFilter:
    """Metadata constraints for hybrid search with fallback support."""

    subject: str
    grade: int
    curriculum: str = "standard"
    chapter: str | None = None
    topic: str | None = None
    problem_type: str | None = None


@dataclass(frozen=True, slots=True)
class EmbeddingVector:
    """Strongly-typed embedding vector encapsulating model provenance and dimensions."""

    values: tuple[float, ...]
    model_name: str
    model_version: str
    dimension: int

    def __post_init__(self) -> None:
        if len(self.values) != self.dimension:
            raise ValueError(
                f"EmbeddingVector length ({len(self.values)}) does not match declared dimension ({self.dimension})."
            )
        if self.dimension <= 0:
            raise ValueError(
                f"EmbeddingVector dimension must be positive, got {self.dimension}."
            )


@dataclass(frozen=True, slots=True)
class ScoredChunk:
    """A retrieved knowledge chunk with explicit score breakdown for audit."""

    chunk: KnowledgeChunk
    final_score: float
    metadata_score: float
    lexical_score: float
    vector_score: float
    source_quality_score: float
    diversity_score: float
    duplicate_penalty: float


@dataclass(frozen=True, slots=True)
class ContextBudgetResult:
    """Allocated prompt context respecting token caps and diversity quotas."""

    selected_chunks: tuple[KnowledgeChunk, ...]
    total_tokens: int
    context_text: str
    token_breakdown: dict[str, int] = field(default_factory=dict)


class MethodMatchResult(APIModel):
    """Result of matching a student's answer against available reference solution methods."""

    matched_method_id: str | None = None
    matched_method_name: str | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    is_unusual_valid_method: bool = False
    notes: str | None = None


class StepAlignment(APIModel):
    """Mapping between a student's extracted step and a reference key step."""

    student_step_index: int = Field(ge=1)
    matched_key_step_id: str | None = None
    similarity_score: float = Field(default=1.0, ge=0.0, le=1.0)
    is_skipped: bool = False
    is_extra_step: bool = False


class VerificationOutcome(APIModel):
    """Outcome of verifying a mathematical or logical transformation."""

    is_valid: bool
    error_type: str | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    evidence: str | None = None
    unsupported_reason: str | None = None


# ==========================================
# 2. PIPELINE A & B PROTOCOLS (RAG & REFERENCE)
# ==========================================


class QueryClassifierProtocol(Protocol):
    """Categorizes question text into subject, topic, and problem type."""

    async def classify(self, question_text: str) -> QueryClassification:
        """Classify problem metadata and return the versioned taxonomy decision."""
        ...


class KnowledgeQualityGateProtocol(Protocol):
    """Validates chunks against strict quality and licensing criteria before indexing."""

    async def evaluate_document(self, document: KnowledgeDocument) -> QualityGateResult:
        """Return document governance and source-quality validation results."""
        ...

    async def evaluate_chunk(
        self, chunk: KnowledgeChunk, document: KnowledgeDocument
    ) -> QualityGateResult:
        """Return chunk completeness and quality validation results."""
        ...


class KnowledgeIngestionProtocol(Protocol):
    """Parses, chunks, verifies, embeds, and indexes knowledge documents."""

    async def ingest_document(
        self,
        document: KnowledgeDocument,
        raw_source: str | list[dict[str, Any]],
    ) -> list[KnowledgeChunk]:
        """Validate, chunk, embed, and persist the knowledge document."""
        ...

    async def ingest_with_report(
        self,
        document: KnowledgeDocument,
        raw_source: str | list[dict[str, Any]],
    ) -> IngestReport:
        """Persist acceptable knowledge chunks and return a validation report."""
        ...


class HybridDiversityRetrieverProtocol(Protocol):
    """Performs metadata-filtered lexical + vector hybrid search with diversity reranking."""

    async def retrieve(
        self,
        query_text: str,
        query_vector: EmbeddingVector,
        classification: QueryClassification,
        top_k: int = 5,
    ) -> list[ScoredChunk]:
        """Return relevant chunks under metadata and governance constraints."""
        ...


class ContextBudgetBuilderProtocol(Protocol):
    """Constructs token-bounded context packs from diverse scored chunks."""

    def build_context(
        self, scored_chunks: Sequence[ScoredChunk], max_tokens: int
    ) -> ContextBudgetResult:
        """Allocate retrieved evidence into the configured context budget."""
        ...


class LLMReferenceResolverProtocol(Protocol):
    """Generates a complete ReferenceKnowledge with solution methods and rubrics."""

    async def resolve_reference(
        self,
        question: StructuredQuestion,
        context: ContextBudgetResult | None = None,
        teacher_solution: str | None = None,
    ) -> ReferenceKnowledge:
        """Select the rubric or solution paths applicable to this submission."""
        ...


# ==========================================
# 3. PIPELINE C PROTOCOLS (STUDENT GRADING)
# ==========================================


class StudentWorkExtractorProtocol(Protocol):
    """Extracts student submission pages into ordered lines with text, LaTeX, and bbox."""

    async def extract(
        self, submission_id: str, question_id: str, image_bytes_list: Sequence[bytes]
    ) -> StudentWorkExtraction:
        """Return extracted content while preserving source provenance."""
        ...


class SolutionPathMatcherProtocol(Protocol):
    """Determines which solving method the student is executing."""

    async def match_path(
        self,
        extraction: StudentWorkExtraction,
        reference: ReferenceKnowledge,
    ) -> MethodMatchResult:
        """Match extracted work to a supported solution path without assigning points."""
        ...


class StepAlignerProtocol(Protocol):
    """Aligns individual student steps to key steps in the selected reference method."""

    async def align_steps(
        self,
        extraction: StudentWorkExtraction,
        reference: ReferenceKnowledge,
        matched_method: MethodMatchResult,
    ) -> list[StepAlignment]:
        """Associate student steps with semantic checkpoints and evidence."""
        ...


class VerifierPluginProtocol(Protocol):
    """Deterministic verifier for a specific STEM domain (e.g. Algebra, Units)."""

    async def verify_step(
        self,
        previous_expression: str | None,
        current_expression: str,
        expected_expression: str | None,
    ) -> VerificationOutcome:
        """Verify one aligned step and return evidence and confidence."""
        ...


class VerifierRouterProtocol(Protocol):
    """Routes aligned steps to deterministic verifiers before escalating to Tier 2 LLM."""

    async def route_and_verify(
        self,
        extraction: StudentWorkExtraction,
        reference: ReferenceKnowledge,
        alignments: Sequence[StepAlignment],
    ) -> list[StepEvaluation]:
        """Choose a verifier tier and return the step verification result."""
        ...


class LLMAdjudicatorProtocol(Protocol):
    """Tier 2 fallback evaluator for ambiguous reasoning or unusual valid steps."""

    async def adjudicate_ambiguous_step(
        self,
        step_text: str,
        expected_step_desc: str,
        context_notes: str,
    ) -> StepEvaluation:
        """Resolve ambiguous step evidence through the injected model."""
        ...


class DeterministicRubricScorerProtocol(Protocol):
    """Applies point deductions, models carry-over errors, and calculates suggested score."""

    def score_submission(
        self,
        reference: ReferenceKnowledge,
        method: MethodMatchResult,
        step_evaluations: Sequence[StepEvaluation],
        ocr_confidence: float,
    ) -> EssayGradingResult:
        """Allocate points from verified evidence under the question score cap."""
        ...


class RiskEvaluatorProtocol(Protocol):
    """Evaluates submission risk level and assigns teacher review flags."""

    def evaluate_risk(
        self,
        grading_result: EssayGradingResult,
        ocr_confidence: float,
        llm_used: bool,
    ) -> ReviewRiskLevel:
        """Return review risk and reasons for the proposed grading result."""
        ...


class AuditTraceStoreProtocol(Protocol):
    """Stores PII-masked audit traces for replayability and governance."""

    async def save_trace(self, trace: GradingAuditTrace) -> None:
        """Persist the grading audit trace without changing teacher-confirmed scores."""
        ...
