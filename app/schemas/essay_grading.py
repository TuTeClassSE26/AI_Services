"""Data schemas and contracts for AI Essay Grading & RAG Pipeline.

Source of Truth:
- docs/TuteClass_AI_Essay_Grading_RAG_Pipeline.md
- docs/AI_ESSAY_GRADING_MASTER_IMPLEMENTATION_PLAN.md
"""

import json
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import AliasChoices, Field, field_validator, model_validator

from app.core.config import get_settings
from app.schemas.chunk import SemanticCheckpoint
from app.schemas.chunk import SolutionMethod as ChunkSolutionMethod
from app.schemas.common import APIModel
from app.schemas.exam_imports import BoundingBox
from app.schemas.jobs import BaseJobMessage, JobMessageEnvelope, JobType

# ==========================================
# 1. ENUMS & CONSTANTS
# ==========================================


class SourceType(StrEnum):
    """Origin of a knowledge document or solution."""

    MINISTRY_TEXTBOOK = "MINISTRY_TEXTBOOK"
    TEACHER_APPROVED = "TEACHER_APPROVED"
    INTERNAL_VERIFIED = "INTERNAL_VERIFIED"
    PUBLIC_WEB = "PUBLIC_WEB"
    SYNTHETIC = "SYNTHETIC"


class AllowedUsage(StrEnum):
    """Governance and license permissions for knowledge chunks and documents."""

    UNKNOWN = "UNKNOWN"
    RESEARCH_ONLY = "RESEARCH_ONLY"
    INTERNAL_EVAL_ONLY = "INTERNAL_EVAL_ONLY"
    PRODUCTION_ALLOWED = "PRODUCTION_ALLOWED"
    REJECTED = "REJECTED"


class ReviewStatus(StrEnum):
    """Review and verification status for curated knowledge and documents."""

    UNREVIEWED = "UNREVIEWED"
    PENDING_TEACHER_REVIEW = "PENDING_TEACHER_REVIEW"
    TEACHER_VERIFIED = "TEACHER_VERIFIED"
    FLAGGED = "FLAGGED"
    REJECTED = "REJECTED"


class ChunkType(StrEnum):
    """Semantic purpose of a knowledge chunk."""

    METHOD = "METHOD"
    WORKED_EXAMPLE = "WORKED_EXAMPLE"
    CONCEPT = "CONCEPT"
    COMMON_ERROR = "COMMON_ERROR"
    RUBRIC_TEMPLATE = "RUBRIC_TEMPLATE"
    EXCEPTION_CASE = "EXCEPTION_CASE"


class ReferenceStatus(StrEnum):
    """State machine lifecycle for ReferenceKnowledge."""

    PENDING = "PENDING"
    CLASSIFYING = "CLASSIFYING"
    RETRIEVING = "RETRIEVING"
    GENERATING = "GENERATING"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    SUPERSEDED = "SUPERSEDED"


class StepEvaluationStatus(StrEnum):
    """Step correctness evaluation classification."""

    CORRECT = "CORRECT"
    PARTIAL_CORRECT = "PARTIAL_CORRECT"
    CALCULATION_ERROR = "CALCULATION_ERROR"
    LOGIC_ERROR = "LOGIC_ERROR"
    CONSEQUENTIAL_ERROR = "CONSEQUENTIAL_ERROR"
    SKIPPED = "SKIPPED"
    AMBIGUOUS = "AMBIGUOUS"
    OCR_UNCERTAIN = "OCR_UNCERTAIN"


class ErrorVerificationStatus(StrEnum):
    """Lifecycle of a taxonomy error attached to a graded step."""

    AI_DETECTED = "AI_DETECTED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    TEACHER_VERIFIED = "TEACHER_VERIFIED"
    TEACHER_CORRECTED = "TEACHER_CORRECTED"
    REJECTED = "REJECTED"


class MathErrorCategory(StrEnum):
    """MVP taxonomy categories for math essay step errors."""

    CALCULATION_ERROR = "CALCULATION_ERROR"
    ALGEBRAIC_ERROR = "ALGEBRAIC_ERROR"
    FORMULA_ERROR = "FORMULA_ERROR"
    CONDITION_ERROR = "CONDITION_ERROR"
    LOGICAL_ERROR = "LOGICAL_ERROR"


# Whitelist: errorCode → expected category (math-error-taxonomy-v1 MVP).
MATH_ERROR_CODE_TO_CATEGORY: dict[str, MathErrorCategory] = {
    "ARITHMETIC_BASIC_ERROR": MathErrorCategory.CALCULATION_ERROR,
    "SIGN_ARITHMETIC_ERROR": MathErrorCategory.CALCULATION_ERROR,
    "FRACTION_ARITHMETIC_ERROR": MathErrorCategory.CALCULATION_ERROR,
    "DECIMAL_PERCENT_ERROR": MathErrorCategory.CALCULATION_ERROR,
    "DISTRIBUTIVE_PROPERTY_ERROR": MathErrorCategory.ALGEBRAIC_ERROR,
    "TRANSPOSE_SIGN_ERROR": MathErrorCategory.ALGEBRAIC_ERROR,
    "LIKE_TERMS_ERROR": MathErrorCategory.ALGEBRAIC_ERROR,
    "COMMON_DENOMINATOR_ERROR": MathErrorCategory.ALGEBRAIC_ERROR,
    "FRACTION_SIMPLIFICATION_ERROR": MathErrorCategory.ALGEBRAIC_ERROR,
    "FACTORISATION_ERROR": MathErrorCategory.ALGEBRAIC_ERROR,
    "EQUIVALENCE_TRANSFORM_ERROR": MathErrorCategory.ALGEBRAIC_ERROR,
    "FORMULA_RECALL_ERROR": MathErrorCategory.FORMULA_ERROR,
    "FORMULA_SUBSTITUTION_ERROR": MathErrorCategory.FORMULA_ERROR,
    "FORMULA_SCOPE_ERROR": MathErrorCategory.FORMULA_ERROR,
    "MISSING_FORMULA_COMPONENT": MathErrorCategory.FORMULA_ERROR,
    "MISSING_DOMAIN_CONDITION": MathErrorCategory.CONDITION_ERROR,
    "IGNORED_GIVEN_CONSTRAINT": MathErrorCategory.CONDITION_ERROR,
    "CONDITION_CHECK_FAILURE": MathErrorCategory.CONDITION_ERROR,
    "UNJUSTIFIED_CONCLUSION": MathErrorCategory.LOGICAL_ERROR,
    "INVALID_INFERENCE": MathErrorCategory.LOGICAL_ERROR,
    "MISSING_PROOF_STEP": MathErrorCategory.LOGICAL_ERROR,
    "CIRCULAR_REASONING": MathErrorCategory.LOGICAL_ERROR,
    "CONTRADICTORY_REASONING": MathErrorCategory.LOGICAL_ERROR,
}


class ReviewRiskLevel(StrEnum):
    """Risk tier determined by the AI grading evaluator."""

    LOW_RISK_READY_FOR_QUICK_APPROVAL = "LOW_RISK_READY_FOR_QUICK_APPROVAL"
    MEDIUM_RISK_REVIEW_RECOMMENDED = "MEDIUM_RISK_REVIEW_RECOMMENDED"
    HIGH_RISK_MANDATORY_REVIEW = "HIGH_RISK_MANDATORY_REVIEW"


class VerifierType(StrEnum):
    """Verifier engine used to check reasoning or calculations."""

    DETERMINISTIC_ALGEBRA = "DETERMINISTIC_ALGEBRA"
    DETERMINISTIC_UNIT = "DETERMINISTIC_UNIT"
    DETERMINISTIC_CHEMICAL = "DETERMINISTIC_CHEMICAL"
    LLM_ADJUDICATOR = "LLM_ADJUDICATOR"
    NONE = "NONE"


# ==========================================
# 2. KNOWLEDGE BASE & GOVERNANCE SCHEMAS
# ==========================================


class KnowledgeDocument(APIModel):
    """Raw document metadata before semantic chunking and ingestion."""

    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    source_type: SourceType = SourceType.PUBLIC_WEB
    source_name: str = Field(min_length=1)
    source_url: str | None = None
    source_quality_rank: int = Field(default=4, ge=1, le=5)
    license: str = "UNKNOWN"
    allowed_usage: AllowedUsage = AllowedUsage.UNKNOWN
    parser_version: str = "parser-v1"
    normalizer_version: str = "norm-v1"
    verified_by_teacher: bool = False
    review_status: ReviewStatus = ReviewStatus.UNREVIEWED
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def validate_governance_rules(self) -> "KnowledgeDocument":
        """Enforce that unverified public web documents cannot be marked PRODUCTION_ALLOWED."""
        if (
            self.source_type == SourceType.PUBLIC_WEB
            and self.allowed_usage == AllowedUsage.PRODUCTION_ALLOWED
        ):
            if (
                not self.verified_by_teacher
                or self.review_status != ReviewStatus.TEACHER_VERIFIED
            ):
                raise ValueError(
                    "PUBLIC_WEB documents require both verified_by_teacher=True and "
                    "review_status=TEACHER_VERIFIED to be PRODUCTION_ALLOWED."
                )
        return self


class KnowledgeChunk(APIModel):
    """Indexed knowledge item retrieved for grounding reference generation."""

    id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    parent_problem_id: str | None = None
    subject: str = Field(min_length=1)
    grade: int = Field(ge=1, le=12)
    curriculum: str = "standard"
    chapter: str | None = None
    lesson: str | None = None
    topic: str | None = None
    problem_type: str = Field(min_length=1)
    method_name: str | None = None
    chunk_type: ChunkType
    content: str = Field(min_length=1)
    embedding_text: str = Field(min_length=1)
    content_hash: str = Field(min_length=1)
    normalized_problem_hash: str | None = None
    normalized_solution_hash: str | None = None
    embedding_model: str | None = None
    embedding_version: str | None = None
    quality_score: float = Field(default=1.0, ge=0.0, le=1.0)
    review_status: ReviewStatus = ReviewStatus.UNREVIEWED
    allowed_usage: AllowedUsage = AllowedUsage.UNKNOWN

    @model_validator(mode="after")
    def validate_chunk_governance(self) -> "KnowledgeChunk":
        """Enforce that chunks cannot be marked PRODUCTION_ALLOWED if unreviewed or rejected."""
        if self.allowed_usage == AllowedUsage.PRODUCTION_ALLOWED:
            if self.review_status != ReviewStatus.TEACHER_VERIFIED:
                raise ValueError(
                    f"KnowledgeChunk cannot be PRODUCTION_ALLOWED with review_status={self.review_status}. "
                    "Must be TEACHER_VERIFIED."
                )
        return self


# ==========================================
# 3. REFERENCE KNOWLEDGE & RUBRIC SCHEMAS
# ==========================================


class KeyStep(APIModel):
    """A required logical step within a reference solution method."""

    step_id: str = Field(min_length=1)
    step_index: int = Field(ge=1)
    description: str = Field(min_length=1)
    mathematical_expression: str | None = None
    expected_result: str | None = None
    points: float = Field(ge=0.0)
    is_mandatory: bool = True
    deduction_rules: list[str] = Field(default_factory=list)


class SolutionMethod(APIModel):
    """A distinct valid solving method for a STEM problem."""

    method_id: str = Field(min_length=1)
    method_name: str = Field(min_length=1)
    is_primary: bool = False
    is_teacher_provided: bool = False
    description: str | None = None
    key_steps: list[KeyStep] = Field(default_factory=list)
    checkpoints: list[SemanticCheckpoint] = Field(default_factory=list)


class RubricItem(APIModel):
    """Granular grading rubric criteria."""

    rubric_id: str = Field(min_length=1)
    key_step_id: str = Field(min_length=1)
    criterion: str = Field(min_length=1)
    max_score: float = Field(ge=0.0)
    partial_credit_allowed: bool = True


class CommonErrorPattern(APIModel):
    """Cataloged typical mistake pattern for diagnosing student step errors."""

    error_code: str = Field(min_length=1)
    error_name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    bad_step_example: str | None = None
    deduction_points: float = Field(default=0.0, ge=0.0)
    feedback_template: str = Field(min_length=1)


class ReferenceKnowledge(APIModel):
    """Immutable, versioned reference solution pack for a published question."""

    id: str = Field(min_length=1)
    idempotency_key: str = Field(min_length=1)
    question_id: str = Field(min_length=1)
    question_content_hash: str = Field(min_length=1)
    syllabus_version: str = "2024-standard"
    rubric_policy_version: str = "rubric-v1"
    version: int = Field(default=1, ge=1)
    status: ReferenceStatus = ReferenceStatus.COMPLETED
    teacher_solution_id: str | None = None
    retrieved_chunk_ids: list[str] = Field(default_factory=list)
    solution_methods: list[SolutionMethod] = Field(min_length=1)
    rubrics: list[RubricItem] = Field(default_factory=list)
    expected_final_answers: list[str] = Field(min_length=1)
    common_errors: list[CommonErrorPattern] = Field(default_factory=list)
    prompt_version: str = "prompt-ref-v1"
    model_name: str = Field(default_factory=lambda: get_settings().openai_chat_model)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# ==========================================
# 4. STUDENT WORK EXTRACTION & GRADING SCHEMAS
# ==========================================


class ExtractedStudentStep(APIModel):
    """One extracted line/step from the student's handwritten or typed submission."""

    step_index: int = Field(ge=1)
    raw_text: str = Field(default="", min_length=0)
    latex_content: str | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    bbox: BoundingBox | None = None
    page_number: int = Field(default=1, ge=1)


class StudentWorkExtraction(APIModel):
    """Parsed student answer prior to alignment and grading."""

    submission_id: str = Field(min_length=1)
    question_id: str = Field(min_length=1)
    overall_ocr_confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    steps: list[ExtractedStudentStep] = Field(min_length=1)


class LessonContext(APIModel):
    """Thông tin buổi học ánh xạ trực tiếp từ bảng public.Lessons của C# Backend."""

    lesson_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "lesson_id", "lessonId", "sessionId", "session_id", "id"
        ),
        description="UUID của buổi học (Lessons.LessonId)",
    )
    lesson_title: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "lesson_title", "lessonTitle", "title", "Title", "name"
        ),
        description="Tên bài học (Lessons.Title)",
    )
    chapter: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "chapter", "chapter_title", "chapterTitle", "ChapterTitle"
        ),
        description="Tên chương học",
    )
    content_summary: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "content_summary",
            "contentSummary",
            "learning_objectives",
            "learningObjectives",
            "description",
            "Description",
        ),
        description="Tóm tắt kiến thức trọng tâm (Lessons.ContentSummary)",
    )
    teacher_note: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "teacher_note", "teacherNote", "TeacherNote", "note"
        ),
        description="Ghi chú sư phạm của giáo viên (Lessons.TeacherNote)",
    )
    subject: str = Field(
        default="Toán",
        validation_alias=AliasChoices("subject", "subject_name", "subjectName"),
        description="Môn học",
    )
    grade: int | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "grade", "grade_level", "gradeLevel", "grade_number"
        ),
        description="Khối lớp; None khi chưa rõ (không mặc định lớp 10)",
    )


class StepError(APIModel):
    """Taxonomy error attached to one graded step (math-error-feedback-schema-v1)."""

    error_id: str = Field(min_length=1)
    error_code: str = Field(min_length=1)
    category: MathErrorCategory
    evidence: str = Field(min_length=1)
    expected_correction: str | None = None
    root_error_id: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    verification_status: ErrorVerificationStatus = ErrorVerificationStatus.AI_DETECTED
    teacher_note: str | None = None

    @model_validator(mode="after")
    def validate_whitelist(self) -> "StepError":
        """Reject error codes / category pairs outside the MVP taxonomy whitelist."""
        expected = MATH_ERROR_CODE_TO_CATEGORY.get(self.error_code)
        if expected is None:
            raise ValueError(
                f"error_code '{self.error_code}' is not in MVP taxonomy whitelist"
            )
        if self.category != expected:
            raise ValueError(
                f"error_code '{self.error_code}' must use category '{expected.value}'"
            )
        return self


class StepEvaluation(APIModel):
    """AI evaluation and diagnosis for an individual student step."""

    step_index: int = Field(ge=1)
    step_name: str | None = Field(default=None, min_length=1)
    matched_key_step_id: str | None = None
    matched_method_id: str | None = None
    awarded_score: float | None = Field(default=None, ge=0.0)
    max_score: float | None = Field(default=None, ge=0.0)
    status: StepEvaluationStatus
    is_first_meaningful_error: bool = False
    consequential_error: bool = False
    deduction: float = Field(default=0.0, ge=0.0)
    feedback: str = Field(min_length=1)
    verifier_type: VerifierType = VerifierType.NONE
    evidence: str | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    errors: list[StepError] = Field(default_factory=list)
    teacher_verified: bool = False

    @model_validator(mode="after")
    def validate_step_score(self) -> "StepEvaluation":
        """Validate paired step allocations and reject out-of-range awards."""
        if (self.awarded_score is None) != (self.max_score is None):
            raise ValueError("awarded_score and max_score must both be present or null")
        if (
            self.awarded_score is not None
            and self.max_score is not None
            and self.awarded_score > self.max_score
        ):
            raise ValueError("awarded_score cannot exceed max_score")
        return self


class EssayGradingResult(APIModel):
    """Complete evaluation output proposed by AI for teacher review."""

    submission_id: str = Field(min_length=1)
    question_id: str = Field(min_length=1)
    reference_id: str = Field(min_length=1)
    reference_version: int = Field(ge=1)
    detected_method_id: str | None = None
    detected_method_name: str | None = None
    detected_alternative_method: bool = Field(
        default=False,
        description="True nếu học sinh giải theo cách khác Barem chuẩn nhưng hoàn toàn đúng và chặt chẽ",
    )
    method_match_confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    max_possible_score: float = Field(ge=0.0)
    suggested_score: float = Field(ge=0.0)
    step_evaluations: list[StepEvaluation] = Field(default_factory=list)
    review_status: ReviewRiskLevel = ReviewRiskLevel.LOW_RISK_READY_FOR_QUICK_APPROVAL
    teacher_review_reasons: list[str] = Field(default_factory=list)

    # Flags cảnh báo rủi ro (Human-in-the-loop)
    is_auto_generated_rubric: bool = Field(
        default=False,
        description="True nếu câu hỏi chưa có Barem gốc và AI phải tự động sinh Barem tạm thời",
    )
    warning_message: str | None = Field(
        default=None,
        description="Thông báo cảnh báo hiển thị trên banner Frontend cho Giáo viên",
    )
    lesson_context: LessonContext | None = Field(
        default=None,
        description="Ngữ cảnh bài học áp dụng được dùng để chấm",
    )
    overall_feedback: str | None = Field(
        default=None,
        description="Nhận xét tổng quan của AI mang phong cách sư phạm",
    )

    tier1_fully_resolved: bool = True
    llm_adjudication_used: bool = False
    token_usage: int = Field(default=0, ge=0)
    estimated_cost_usd: float = Field(default=0.0, ge=0.0)
    latency_ms: int = Field(default=0, ge=0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def validate_score_cap(self) -> "EssayGradingResult":
        """Enforce the critical invariant: suggested_score cannot exceed max_possible_score."""
        if self.suggested_score > self.max_possible_score:
            raise ValueError(
                f"suggested_score ({self.suggested_score}) cannot exceed max_possible_score ({self.max_possible_score})."
            )
        return self


# ==========================================
# 5. AUDIT REPLAY & TEACHER FEEDBACK SCHEMAS
# ==========================================


class GradingAuditTrace(APIModel):
    """PII-masked replay trace documenting why a specific score was suggested."""

    replay_id: str = Field(min_length=1)
    submission_id: str = Field(min_length=1)
    question_id: str = Field(min_length=1)
    reference_id: str = Field(min_length=1)
    reference_version: int = Field(ge=1)
    retrieved_chunk_ids: list[str] = Field(default_factory=list)
    chunk_versions: dict[str, str] = Field(default_factory=dict)
    selected_context_snapshot_hash: str = Field(min_length=1)
    verifier_results: list[dict[str, Any]] = Field(default_factory=list)
    llm_adjudicator_reason: str | None = None
    prompt_version: str = "prompt-grade-v1"
    model_name: str = Field(default_factory=lambda: get_settings().openai_chat_model)
    tier_resolved: str = "TIER_1_DETERMINISTIC"
    token_cost: int = Field(default=0, ge=0)
    latency_ms: int = Field(default=0, ge=0)
    masked_student_identifier: str = Field(min_length=1)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class TeacherGradingFeedback(APIModel):
    """Record of teacher review/overrides used for continuous benchmark eval."""

    id: str = Field(min_length=1)
    submission_id: str = Field(min_length=1)
    question_id: str = Field(min_length=1)
    reference_version: int = Field(ge=1)
    ai_suggested_score: float = Field(ge=0.0)
    teacher_final_score: float = Field(ge=0.0)
    score_delta: float = 0.0
    teacher_correction_reason: str | None = None
    changed_steps: list[int] = Field(default_factory=list)
    subject: str = Field(min_length=1)
    grade: int = Field(ge=1, le=12)
    topic: str | None = None
    problem_type: str | None = None
    detected_method: str | None = None
    ocr_confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# ==========================================
# 6. RABBITMQ MESSAGING & QUEUE SCHEMAS
# ==========================================

ESSAY_GRADING_REQUESTED_ROUTING_KEY = "essay.grading.requested.v1"
ESSAY_GRADING_COMPLETED_ROUTING_KEY = "essay.grading.completed.v1"
ESSAY_GRADING_FAILED_ROUTING_KEY = "essay.grading.failed.v1"


class EssayGradingRequested(BaseJobMessage):
    """Command payload sent by C# Backend when student submits an essay answer."""

    job_type: Literal[JobType.ESSAY_GRADING] = JobType.ESSAY_GRADING
    submission_id: str = Field(
        ...,
        validation_alias=AliasChoices(
            "submission_id", "submissionId", "attempt_id", "attemptId"
        ),
        min_length=1,
    )
    question_id: str = Field(
        ...,
        validation_alias=AliasChoices("question_id", "questionId"),
        min_length=1,
    )
    subject: str = Field(default="Toán", min_length=1)
    grade: int | None = Field(default=None, ge=1, le=12)
    max_possible_score: float = Field(
        default=1.0,
        validation_alias=AliasChoices(
            "max_possible_score", "maxPossibleScore", "maxScore"
        ),
        gt=0.0,
    )
    topic: str | None = None
    question_text: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "question_text", "questionText", "rawProblem", "raw_problem"
        ),
    )
    reference_method: (
        dict[str, Any] | SolutionMethod | ChunkSolutionMethod | str | None
    ) = Field(
        default=None,
        validation_alias=AliasChoices("reference_method", "referenceMethod", "rubric"),
        description="Custom rubric/method provided by teacher (if already configured, bypasses RAG)",
    )

    @field_validator("reference_method", mode="before")
    @classmethod
    def _parse_reference_method_str(cls, val: Any) -> Any:
        """Parse JSON string into dict if C# Backend sends double-encoded JSON string for rubric."""
        if isinstance(val, str) and val.strip().startswith("{"):
            try:
                return json.loads(val)
            except json.JSONDecodeError as error:
                raise ValueError("Invalid reference rubric JSON") from error
        return val

    lesson_context: LessonContext | None = Field(
        default=None,
        validation_alias=AliasChoices("lesson_context", "lessonContext"),
        description="Thông tin buổi học từ bảng Lessons",
    )
    student_work: StudentWorkExtraction = Field(
        ...,
        validation_alias=AliasChoices(
            "student_work", "studentWork", "studentAnswer", "student_answer"
        ),
    )


class EssayGradingCompleted(APIModel):
    """Event payload published when grading evaluation succeeds, matching C# Backend contract."""

    schema_version: int = Field(default=1)
    event_id: UUID = Field(default_factory=uuid4)
    job_id: UUID = Field(default_factory=uuid4)
    attempt_id: UUID | None = None
    question_id: UUID | None = None
    score: float = Field(default=0.0)
    feedback: str = Field(default="")
    rubric_breakdown: str | None = None
    step_alignment_details: str | None = None
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    # Backward compatibility / python helpers
    correlation_id: str | None = None
    result: EssayGradingResult | None = None

    @property
    def submission_id(self) -> str:
        """Return the submission identity used by the consumer."""
        return str(self.attempt_id)


class EssayGradingFailed(APIModel):
    """Event payload published when grading evaluation permanently fails."""

    schema_version: int = Field(default=1)
    event_id: UUID = Field(default_factory=uuid4)
    job_id: UUID = Field(default_factory=uuid4)
    attempt_id: UUID | None = None
    question_id: UUID | None = None
    error_code: str = Field(min_length=1)
    error_message: str = Field(min_length=1)
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    correlation_id: str | None = None

    @property
    def submission_id(self) -> str:
        """Return the submission identity used by the consumer."""
        return str(self.attempt_id)


# ==========================================
# 5. WHOLE SUBMISSION BATCH GRADING SCHEMAS
# ==========================================

SUBMISSION_GRADING_REQUESTED_ROUTING_KEY = "submission.grading.requested.v1"
SUBMISSION_GRADING_COMPLETED_ROUTING_KEY = "submission.grading.completed.v1"
SUBMISSION_GRADING_FAILED_ROUTING_KEY = "submission.grading.failed.v1"


class SubmissionGradingFailed(APIModel):
    """Event published when an entire student submission batch fails to grade."""

    schema_version: int = Field(default=1)
    event_id: UUID = Field(default_factory=uuid4)
    job_id: UUID = Field(default_factory=uuid4)
    submission_id: UUID
    student_id: str | None = None
    error_code: str = Field(min_length=1)
    error_message: str = Field(min_length=1)
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class SubmissionQuestionAnswer(APIModel):
    """Single question item inside a full student submission."""

    question_id: str = Field(
        ...,
        validation_alias=AliasChoices("question_id", "questionId", "id"),
    )
    question_text: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "question_text", "questionText", "rawProblem", "raw_problem"
        ),
    )
    max_possible_score: float = Field(
        default=1.0,
        validation_alias=AliasChoices(
            "max_possible_score", "maxPossibleScore", "maxScore"
        ),
        gt=0.0,
    )
    reference_method: (
        dict[str, Any] | SolutionMethod | ChunkSolutionMethod | str | None
    ) = Field(
        default=None,
        validation_alias=AliasChoices("reference_method", "referenceMethod", "rubric"),
    )

    @field_validator("reference_method", mode="before")
    @classmethod
    def _parse_reference_method_str(cls, val: Any) -> Any:
        """Parse JSON string into dict if C# Backend sends double-encoded JSON string for rubric."""
        if isinstance(val, str) and val.strip().startswith("{"):
            try:
                return json.loads(val)
            except json.JSONDecodeError as error:
                raise ValueError("Invalid reference rubric JSON") from error
        return val

    student_work: StudentWorkExtraction = Field(
        ...,
        validation_alias=AliasChoices(
            "student_work", "studentWork", "studentAnswer", "student_answer"
        ),
    )


class SubmissionGradingRequested(BaseJobMessage):
    """Command payload sent by C# Backend for a full student submission (containing N questions)."""

    job_type: Literal[JobType.SUBMISSION_GRADING, JobType.ESSAY_GRADING] = (
        JobType.SUBMISSION_GRADING
    )
    submission_id: str = Field(
        ...,
        validation_alias=AliasChoices(
            "submission_id", "submissionId", "attempt_id", "attemptId"
        ),
        min_length=1,
    )
    student_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("student_id", "studentId"),
    )
    assignment_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("assignment_id", "assignmentId"),
    )
    subject: str = Field(default="Toán", min_length=1)
    grade: int | None = Field(default=None, ge=1, le=12)
    topic: str | None = None
    lesson_context: LessonContext | None = Field(
        default=None,
        validation_alias=AliasChoices("lesson_context", "lessonContext"),
    )
    questions: list[SubmissionQuestionAnswer] = Field(
        ...,
        validation_alias=AliasChoices("questions", "answers", "essayQuestions"),
        min_length=1,
    )


class QuestionGradingDetail(APIModel):
    """Grading result for a single question within a submission batch."""

    question_id: UUID
    score: float = Field(default=0.0)
    max_possible_score: float = Field(default=1.0)
    feedback: str = Field(default="")
    rubric_breakdown: str | None = None
    step_alignment_details: str | None = None
    suggested_score: float = Field(default=0.0)
    max_score: float = Field(default=1.0)
    review_status: str | None = None
    teacher_review_reasons: list[str] = Field(default_factory=list)
    step_evaluations: list[dict[str, Any]] = Field(default_factory=list)


class QuestionGradingFailure(APIModel):
    """A question that could not be graded while the rest of the submission succeeded."""

    question_id: UUID
    error_code: str = Field(default="AI_GRADING_FAILED")
    error_message: str = Field(default="")


class SubmissionGradingCompleted(APIModel):
    """Event published when an entire student submission (all N questions) finishes grading."""

    schema_version: int = Field(default=1)
    event_id: UUID = Field(default_factory=uuid4)
    job_id: UUID = Field(default_factory=uuid4)
    submission_id: UUID
    student_id: str | None = None
    total_score: float = Field(default=0.0)
    total_max_score: float = Field(default=0.0)
    graded_questions: list[QuestionGradingDetail] = Field(default_factory=list)
    failed_questions: list[QuestionGradingFailure] = Field(default_factory=list)
    overall_feedback: str | None = None
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# ==========================================
# 6. BATCH RUBRIC GENERATION RABBITMQ SCHEMAS
# ==========================================

RUBRIC_BATCH_GENERATION_REQUESTED_ROUTING_KEY = "rubric.generate.batch"
RUBRIC_BATCH_GENERATION_COMPLETED_ROUTING_KEY = "rubric.generate.batch.completed"
RUBRIC_BATCH_GENERATION_FAILED_ROUTING_KEY = "rubric.generate.batch.failed"


class BatchRubricQuestionItem(APIModel):
    """Question item within a BatchRubricGenerationRequested message."""

    question_id: str = Field(
        ...,
        validation_alias=AliasChoices(
            "question_id", "questionId", "id", "question_code"
        ),
    )
    question_content: str = Field(
        ...,
        validation_alias=AliasChoices(
            "question_content",
            "questionContent",
            "content",
            "raw_problem",
            "rawProblem",
            "problem_text",
        ),
    )
    max_score: float = Field(
        default=1.0,
        validation_alias=AliasChoices("max_score", "maxScore"),
    )
    subject: str | None = Field(
        default=None,
        validation_alias=AliasChoices("subject", "subjectName", "subject_name"),
    )
    grade_level: int | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "grade_level", "gradeLevel", "grade", "grade_number"
        ),
    )
    chapter_title: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "chapter_title", "chapterTitle", "topic", "chapter"
        ),
    )
    lesson_title: str | None = Field(
        default=None,
        validation_alias=AliasChoices("lesson_title", "lessonTitle"),
    )
    teacher_feedback: str | None = None
    current_rubric: Any | None = None
    raw_solution: str | None = None
    existing_solution_key: str | None = None
    session_info: LessonContext | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "session_info", "sessionInfo", "lesson_context", "lessonContext"
        ),
    )


class BatchRubricGenerationRequested(JobMessageEnvelope):
    """Command payload received from RabbitMQ when C# Backend publishes a batch rubric generation job."""

    job_type: JobType = JobType.ESSAY_GRADING
    owner_teacher_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "owner_teacher_id", "ownerTeacherId", "teacher_id", "teacherId"
        ),
        description="Giáo viên yêu cầu tạo barem (phạm vi RAG)",
    )
    batch_job_id: str = Field(
        ...,
        validation_alias=AliasChoices(
            "batch_job_id", "batchJobId", "batch_id", "batchId"
        ),
    )
    job_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("job_id", "jobId"),
    )
    assignment_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("assignment_id", "assignmentId"),
    )
    subject: str | None = Field(
        default=None,
        validation_alias=AliasChoices("subject", "subjectName", "subject_name"),
    )
    grade_level: int | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "grade_level", "gradeLevel", "grade", "grade_number"
        ),
    )
    topic: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "topic", "chapter_title", "chapterTitle", "chapter"
        ),
    )
    lesson_context: LessonContext | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "lesson_context", "lessonContext", "session_info", "sessionInfo"
        ),
    )
    total_score: float | None = Field(
        default=None,
        gt=0.0,
        validation_alias=AliasChoices(
            "total_score",
            "totalScore",
            "assignment_total_score",
            "assignmentTotalScore",
        ),
        description="Tổng điểm cả bài/đề, để ước lượng tỷ trọng từng câu (None khi chưa rõ)",
    )
    questions: list[BatchRubricQuestionItem] = Field(..., min_length=1)


class BatchRubricGenerationCompleted(APIModel):
    """Event payload published to RabbitMQ when batch rubric generation completes."""

    event_id: UUID = Field(default_factory=uuid4)
    batch_job_id: UUID
    job_id: UUID | None = None
    assignment_id: UUID | None = None
    status: str = "COMPLETED"
    total_count: int
    success_count: int
    rubrics: list[dict[str, Any]] = Field(default_factory=list)
    # Questions whose rubric could not be generated while the others succeeded.
    failed_questions: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class BatchRubricGenerationFailed(APIModel):
    """Event payload published to RabbitMQ when batch rubric generation fails."""

    batch_job_id: UUID
    job_id: UUID | None = None
    assignment_id: UUID | None = None
    status: str = "FAILED"
    error_code: str
    error_message: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
