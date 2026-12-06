"""Contracts for the exam import command, pipeline, and integration events."""

import re
import unicodedata
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from app.schemas.common import APIModel
from app.schemas.jobs import BaseJobMessage, JobType

EXAM_IMPORT_REQUESTED_ROUTING_KEY = "exam.import.requested.v1"
EXAM_IMPORT_PROGRESS_ROUTING_KEY = "exam.import.progressed.v1"
EXAM_IMPORT_COMPLETED_ROUTING_KEY = "exam.import.completed.v1"
EXAM_IMPORT_FAILED_ROUTING_KEY = "exam.import.failed.v1"


class SourceDocumentType(StrEnum):
    """Source formats supported by the exam-import contract."""

    PDF = "pdf"
    DOCX = "docx"
    PPTX = "pptx"
    DOC = "doc"
    WPD = "wpd"
    ODT = "odt"


class BlockType(StrEnum):
    """Semantic categories for normalized document blocks."""

    TEXT = "text"
    FORMULA = "formula"
    IMAGE = "image"
    TABLE = "table"


class CandidateSource(StrEnum):
    """Provider or technique that produced an extraction candidate."""

    MATHPIX = "mathpix"
    AZURE = "azure"
    OMML = "omml"
    PIX2TEX = "pix2tex"
    TEACHER = "teacher"


class RiskSeverity(StrEnum):
    """Review severity used to prioritize extraction issues."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ReviewIssueStatus(StrEnum):
    """Resolution state of an issue awaiting teacher review."""

    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    REJECTED = "rejected"


class ReviewIssueType(StrEnum):
    """Typed extraction and structure problems requiring review."""

    LOW_CONFIDENCE = "lowConfidence"
    IDENTITY_CONFLICT = "identityConflict"
    FORMULA_CONFLICT = "formulaConflict"
    INVALID_LATEX = "invalidLatex"
    MISSING_CHOICE = "missingChoice"
    MISSING_FIGURE = "missingFigure"
    PAGE_BREAK_ANOMALY = "pageBreakAnomaly"
    QUESTION_SEQUENCE_WARNING = "questionSequenceWarning"
    STRUCTURE_ANOMALY = "structureAnomaly"


class ExamImportStage(StrEnum):
    """Ordered stages reported in import progress events."""

    DOWNLOADING = "downloading"
    GENERATING_PREVIEW = "generatingPreview"
    EXTRACTING = "extracting"
    PROCESSING_FORMULAS = "processingFormulas"
    NORMALIZING = "normalizing"
    EVALUATING_RISK = "evaluatingRisk"
    RESOLVING_STRUCTURE = "resolvingStructure"
    VALIDATING = "validating"
    SAVING_ARTIFACTS = "savingArtifacts"


class ObjectStorageReference(APIModel):
    """A reference to a large object; file bytes never travel through RabbitMQ."""

    key: str = Field(min_length=1)
    bucket: str | None = None
    etag: str | None = None
    content_type: str | None = None


class BoundingBox(APIModel):
    """Page-relative coordinates normalized to the range 0..1."""

    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def validate_page_bounds(self) -> "BoundingBox":
        """Reject inverted or out-of-range normalized page coordinates."""
        if self.x + self.width > 1 or self.y + self.height > 1:
            raise ValueError("bounding box must stay inside the normalized page")
        return self


class Candidate(APIModel):
    """Alternative text or formula interpretation with provider confidence."""

    source: CandidateSource | str
    value: str = Field(min_length=1)
    confidence: float | None = Field(default=None, ge=0, le=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DocumentBlock(APIModel):
    """Stable source block with normalized geometry and extraction candidates."""

    block_id: UUID = Field(default_factory=uuid4)
    page_number: int = Field(ge=1)
    block_type: BlockType
    bbox: BoundingBox | None = None
    text: str | None = None
    candidates: list[Candidate] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ReviewIssue(APIModel):
    """Detected risk linked to source blocks for teacher review."""

    issue_id: UUID = Field(default_factory=uuid4)
    page_number: int = Field(ge=1)
    issue_type: ReviewIssueType
    severity: RiskSeverity
    status: ReviewIssueStatus = ReviewIssueStatus.UNVERIFIED
    block_id: UUID | None = None
    bbox: BoundingBox | None = None
    message: str | None = None
    candidates: list[Candidate] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class QuestionChoice(APIModel):
    """Answer option and its source-block provenance."""

    label: str = Field(min_length=1)
    content: str = Field(min_length=1)
    source_block_ids: list[UUID] = Field(default_factory=list)


class QuestionStatement(APIModel):
    """One đúng/sai claim judged on its own. ``is_correct`` is set only from a printed key."""

    id: str = Field(min_length=1, max_length=4)
    content: str = Field(min_length=1)
    is_correct: bool | None = None
    source_block_ids: list[UUID] = Field(default_factory=list)


class StructuredQuestion(APIModel):
    """Parsed question content, type, and source provenance."""

    question_id: UUID = Field(default_factory=uuid4)
    sequence: int | None = Field(default=None, ge=1)
    stem: str = Field(min_length=1)
    choices: list[QuestionChoice] = Field(default_factory=list)
    statements: list[QuestionStatement] = Field(default_factory=list)
    answer: str | None = None
    answers: list[str] = Field(default_factory=list)
    question_type: Literal["mcq", "essay", "true_false"] | None = None
    image: str | None = None
    source_block_ids: list[UUID] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    score: float | None = Field(
        default=None,
        gt=0,
        description=(
            "Points the document gives this question ('(2 điểm)', 'mỗi câu 2 điểm'). "
            "The Backend scales all scores to a total of 10, keeping these proportions."
        ),
    )

    @model_validator(mode="after")
    def _score_from_stem(self) -> "StructuredQuestion":
        if self.score is None:
            self.score = score_written_in_stem(self.stem)
        return self


_STEM_SCORE = re.compile(
    r"[(\[]\s*(\d+(?:[.,]\d+)?)\s*(?:điểm|đ)\s*[)\]]", re.IGNORECASE
)


def score_written_in_stem(stem: str | None) -> float | None:
    """The points printed beside a question, e.g. 'Câu 3 (2,5 điểm)'."""
    if not stem:
        return None
    # Points are printed right after "Câu N" ("Câu 3 (2 điểm). ..."); further in, "(20đ)"
    # is more likely a price in the problem itself.
    head = unicodedata.normalize("NFC", stem)[:40]
    match = _STEM_SCORE.search(head)
    if not match:
        return None
    value = float(match.group(1).replace(",", "."))
    return value if value > 0 else None


class ExamImportRequested(BaseJobMessage):
    """Versioned queue command referencing an immutable source object."""

    job_type: Literal[JobType.EXAM_IMPORT] = JobType.EXAM_IMPORT
    document_id: UUID
    tenant_id: UUID
    source: ObjectStorageReference
    source_type: SourceDocumentType
    original_file_name: str = Field(min_length=1)


class ExamImportResult(APIModel):
    """Validated questions and review issues persisted as an import artifact."""

    document_id: UUID
    blocks: list[DocumentBlock] = Field(default_factory=list)
    questions: list[StructuredQuestion] = Field(default_factory=list)
    review_issues: list[ReviewIssue] = Field(default_factory=list)
    processing_version: str = "exam-import-v1"


class IssueSummary(APIModel):
    """Counts of unresolved review issues grouped by severity."""

    low: int = Field(default=0, ge=0)
    medium: int = Field(default=0, ge=0)
    high: int = Field(default=0, ge=0)
    critical: int = Field(default=0, ge=0)

    @classmethod
    def from_issues(cls, issues: list[ReviewIssue]) -> "IssueSummary":
        """Count unresolved issues by severity without modifying the issues."""
        counts = {severity: 0 for severity in RiskSeverity}
        for issue in issues:
            counts[issue.severity] += 1
        return cls(
            low=counts[RiskSeverity.LOW],
            medium=counts[RiskSeverity.MEDIUM],
            high=counts[RiskSeverity.HIGH],
            critical=counts[RiskSeverity.CRITICAL],
        )


class BaseExamImportEvent(APIModel):
    """Versioned job and event identity shared by import notifications."""

    schema_version: Literal[1] = 1
    event_id: UUID = Field(default_factory=uuid4)
    job_id: UUID
    correlation_id: str | None = None
    document_id: UUID
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ExamImportProgressed(BaseExamImportEvent):
    """Stage and progress percentage reported while an import runs."""

    stage: ExamImportStage
    progress_percent: int | None = Field(default=None, ge=0, le=100)


class ExamImportCompleted(BaseExamImportEvent):
    """Terminal success event referencing stored result and preview artifacts."""

    status: Literal["reviewRequired"] = "reviewRequired"
    result: ObjectStorageReference
    preview: ObjectStorageReference
    issue_summary: IssueSummary


class ExamImportFailed(BaseExamImportEvent):
    """Terminal import failure with a typed code and safe description."""

    status: Literal["failed"] = "failed"
    error_code: str = Field(min_length=1)
    error_message: str = Field(min_length=1)
    retryable: bool = False
