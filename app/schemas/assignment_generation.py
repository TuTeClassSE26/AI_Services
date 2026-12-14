"""Contracts for AI assignment generation jobs and verified question payloads."""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, model_validator

from app.schemas.chunk import SolutionMethod
from app.schemas.common import APIModel
from app.schemas.essay_grading import LessonContext
from app.schemas.jobs import BaseJobMessage, JobType

ASSIGNMENT_GENERATION_REQUESTED_ROUTING_KEY = "ai.assignment.generate.requested"
ASSIGNMENT_GENERATION_PROGRESS_ROUTING_KEY = "ai.assignment.generate.progress"
ASSIGNMENT_GENERATION_COMPLETED_ROUTING_KEY = "ai.assignment.generate.completed"
ASSIGNMENT_GENERATION_FAILED_ROUTING_KEY = "ai.assignment.generate.failed"


class QuestionKind(StrEnum):
    """Enumerate question kind values."""

    MCQ = "mcq"
    TRUE_FALSE = "true_false"
    ESSAY = "essay"


class Difficulty(StrEnum):
    """Represent difficulty data."""

    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"
    # Vận dụng cao: only set by a question plan (learning-path challenge sets); the teacher's difficulty
    # distribution stays easy / medium / hard.
    VERY_HARD = "very_hard"

    def level_label(self) -> str:
        """Vietnamese cognitive level shown to the writer. The stored code stays easy/medium/hard."""
        return {
            Difficulty.EASY: "Nhận biết",
            Difficulty.MEDIUM: "Thông hiểu",
            Difficulty.HARD: "Vận dụng",
            Difficulty.VERY_HARD: "Vận dụng cao (nhiều bước, không theo mẫu, phải kết hợp nhiều kiến thức)",
        }[self]


class VerificationStatus(StrEnum):
    """Enumerate verification status values."""

    PASSED = "passed"
    NEEDS_REVIEW = "needs_review"


class QuestionDistribution(APIModel):
    """Represent question distribution data."""

    mcq: int = Field(ge=0)
    true_false: int = Field(ge=0)
    essay: int = Field(ge=0)


class DifficultyDistribution(APIModel):
    """Represent difficulty distribution data."""

    easy: float = Field(ge=0, le=1)
    medium: float = Field(ge=0, le=1)
    hard: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def weights_sum_to_one(self) -> "DifficultyDistribution":
        """Ensure requested difficulty weights sum to one."""
        total = self.easy + self.medium + self.hard
        if abs(total - 1.0) > 1e-4:
            raise ValueError("difficulty distribution must sum to 1")
        return self


class PlannedQuestion(APIModel):
    """One question slot bound to a topic, type, and difficulty."""

    topic: str = Field(min_length=1)
    question_type: QuestionKind
    difficulty: Difficulty
    # Teacher's choice for this slot: True asks for a figure, False forbids one, None lets
    # the topic/difficulty allocation decide.
    requires_visual: bool | None = None
    # Where the slot's knowledge sits in the curriculum tree (chapter and lesson names).
    # Decide the figure family and the knowledge scope per slot when a test spans chapters.
    chapter: str | None = None
    lesson: str | None = None


class TeacherRequest(APIModel):
    """Structured request from the teacher. Counts and scores are not free text."""

    subject: str = Field(min_length=1)
    grade: int = Field(ge=1, le=12)
    chapter: str | None = None
    topics: list[str] = Field(min_length=1)
    question_count: int = Field(ge=1, le=50)
    question_distribution: QuestionDistribution
    difficulty_distribution: DifficultyDistribution
    total_score: float = Field(gt=0)
    lesson_context: LessonContext | None = None
    question_plan: list[PlannedQuestion] | None = None

    @model_validator(mode="after")
    def distribution_matches_count(self) -> "TeacherRequest":
        """Ensure requested difficulty counts match the question count."""
        allocated = (
            self.question_distribution.mcq
            + self.question_distribution.true_false
            + self.question_distribution.essay
        )
        if allocated != self.question_count:
            raise ValueError("question distribution must add up to question_count")
        plan = self.question_plan
        if not plan:
            return self
        if len(plan) != self.question_count:
            raise ValueError("question plan length must equal question_count")
        counts = {
            QuestionKind.MCQ: 0,
            QuestionKind.TRUE_FALSE: 0,
            QuestionKind.ESSAY: 0,
        }
        for item in plan:
            counts[item.question_type] += 1
        if (
            counts[QuestionKind.MCQ] != self.question_distribution.mcq
            or counts[QuestionKind.TRUE_FALSE] != self.question_distribution.true_false
            or counts[QuestionKind.ESSAY] != self.question_distribution.essay
        ):
            raise ValueError("question plan must match question distribution")
        return self


class VisualRole(StrEnum):
    """Whether a figure carries data the student needs to solve the item."""

    NONE = "none"
    DATA = "data"
    # The stem states every datum in words (an exam-style composite geometry problem);
    # the figure is drawn from the same construction to support the reasoning.
    SCAFFOLD = "scaffold"


class QuestionBlueprint(APIModel):
    """Represent question blueprint data."""

    sequence: int = Field(ge=1)
    question_type: QuestionKind
    topic: str = Field(min_length=1)
    difficulty: Difficulty
    score: float = Field(gt=0)
    requires_visual: bool = False
    visual_role: VisualRole = VisualRole.NONE
    visual_family: str | None = None
    figure_source: str | None = None
    # Chapter and lesson of the slot's knowledge, when the request names them per slot.
    chapter: str | None = None
    lesson: str | None = None


class FigureSourceDraft(APIModel):
    """Hidden figure data written before the student-facing stem."""

    figure_source: str = Field(min_length=1)


class McqChoice(APIModel):
    """Represent mcq choice data."""

    label: str = Field(min_length=1, max_length=4)
    content: str = Field(min_length=1)


class McqDraft(APIModel):
    """Generator output without a model answer."""

    stem: str = Field(min_length=1)
    choices: list[McqChoice] = Field(min_length=2)


class McqDraftWithSolution(McqDraft):
    """Generator output plus an unverified solution and label."""

    solution: str = Field(min_length=1)
    model_answer: str = Field(min_length=1, max_length=4)


class SequencedMcqDraft(McqDraft):
    """One MCQ inside a batch writer response."""

    sequence: int = Field(ge=1)


class SequencedMcqDraftWithSolution(McqDraftWithSolution):
    """One MCQ with solution inside a batch writer response."""

    sequence: int = Field(ge=1)


class McqBatchDraft(APIModel):
    """Batch writer output for several MCQ slots."""

    items: list[SequencedMcqDraft] = Field(min_length=1)


class McqBatchDraftWithSolution(APIModel):
    """Batch writer output for several MCQ slots with solutions."""

    items: list[SequencedMcqDraftWithSolution] = Field(min_length=1)


class TrueFalseStatementDraft(APIModel):
    """Represent true false statement draft data."""

    id: str = Field(min_length=1)
    content: str = Field(min_length=1)


class TrueFalseStatementDraftWithVerdict(TrueFalseStatementDraft):
    """One statement plus the model's unverified verdict."""

    model_is_correct: bool


class TrueFalseDraft(APIModel):
    """Generator output. Truth values are intentionally absent."""

    stem: str = Field(min_length=1)
    statements: list[TrueFalseStatementDraft] = Field(min_length=1)


class TrueFalseDraftWithSolution(APIModel):
    """Generator output plus an unverified solution and per-statement verdicts."""

    stem: str = Field(min_length=1)
    solution: str = Field(min_length=1)
    statements: list[TrueFalseStatementDraftWithVerdict] = Field(min_length=1)


class SequencedTrueFalseDraft(TrueFalseDraft):
    """One true/false item inside a batch writer response."""

    sequence: int = Field(ge=1)


class SequencedTrueFalseDraftWithSolution(TrueFalseDraftWithSolution):
    """One true/false item with solution inside a batch writer response."""

    sequence: int = Field(ge=1)


class TrueFalseBatchDraft(APIModel):
    """Batch writer output for several true/false slots."""

    items: list[SequencedTrueFalseDraft] = Field(min_length=1)


class TrueFalseBatchDraftWithSolution(APIModel):
    """Batch writer output for several true/false slots with solutions."""

    items: list[SequencedTrueFalseDraftWithSolution] = Field(min_length=1)


class EssayDraft(APIModel):
    """Generator output. The reference solution is produced later."""

    stem: str = Field(min_length=1)


class SequencedEssayDraft(EssayDraft):
    """One essay stem inside a batch writer response."""

    sequence: int = Field(ge=1)


class EssayBatchDraft(APIModel):
    """Batch writer output for several essay stems."""

    items: list[SequencedEssayDraft] = Field(min_length=1)


class TrueFalseStatement(APIModel):
    """Represent true false statement data."""

    id: str = Field(min_length=1)
    content: str = Field(min_length=1)
    is_correct: bool | None = None
    model_is_correct: bool | None = None


class GeneratedQuestionBase(APIModel):
    """Represent generated question base data."""

    sequence: int = Field(ge=1)
    stem: str = Field(min_length=1)
    difficulty: Difficulty
    score: float = Field(gt=0)
    verification_status: VerificationStatus
    reject_reasons: list[str] = Field(default_factory=list)
    retrieved_chunk_ids: list[str] = Field(default_factory=list)
    visual_role: VisualRole = VisualRole.NONE
    figure_source: str | None = None
    # The same item written without its figure (figure data in the stem, no "hình vẽ bên"):
    # what the teacher publishes if the figure cannot be drawn or is rejected.
    text_fallback_stem: str | None = None


class GeneratedMcq(GeneratedQuestionBase):
    """Represent generated mcq data."""

    question_type: Literal[QuestionKind.MCQ] = QuestionKind.MCQ
    choices: list[McqChoice]
    correct_labels: list[str] = Field(default_factory=list)
    solution: str = ""
    model_answer: str = ""


class GeneratedTrueFalse(GeneratedQuestionBase):
    """Represent generated true false data."""

    question_type: Literal[QuestionKind.TRUE_FALSE] = QuestionKind.TRUE_FALSE
    statements: list[TrueFalseStatement]
    solution: str = ""


class GeneratedEssay(GeneratedQuestionBase):
    """Represent generated essay data."""

    question_type: Literal[QuestionKind.ESSAY] = QuestionKind.ESSAY
    solution_method: SolutionMethod
    alternative_methods: list[SolutionMethod] = Field(
        default_factory=list,
        description="Other accepted ways to solve it, each with its own checkpoints",
    )
    final_answer: str = ""
    common_pitfalls: list[str] = Field(default_factory=list)
    review_warnings: list[str] = Field(
        default_factory=list,
        description="Rubric self-check doubts left for the teacher to review",
    )


GeneratedQuestion = Annotated[
    GeneratedMcq | GeneratedTrueFalse | GeneratedEssay,
    Field(discriminator="question_type"),
]


class AssignmentGenerationResult(APIModel):
    """Represent assignment generation result data."""

    questions: list[GeneratedQuestion]


class AssignmentGenerationRequested(BaseJobMessage):
    """Represent assignment generation requested data."""

    job_type: Literal[JobType.ASSIGNMENT_GENERATE] = JobType.ASSIGNMENT_GENERATE
    request: TeacherRequest


class AssignmentGenerationProgress(BaseJobMessage):
    """Represent assignment generation progress data."""

    job_type: Literal[JobType.ASSIGNMENT_GENERATE] = JobType.ASSIGNMENT_GENERATE
    completed_questions: int = Field(ge=0)
    total_questions: int = Field(ge=1)
    stage: str = Field(min_length=1)


class AssignmentGenerationCompleted(BaseJobMessage):
    """Represent assignment generation completed data."""

    job_type: Literal[JobType.ASSIGNMENT_GENERATE] = JobType.ASSIGNMENT_GENERATE
    questions: list[GeneratedQuestion]


class AssignmentGenerationFailed(BaseJobMessage):
    """Represent assignment generation failed data."""

    job_type: Literal[JobType.ASSIGNMENT_GENERATE] = JobType.ASSIGNMENT_GENERATE
    error_code: str = Field(min_length=1)
    error_message: str = Field(min_length=1)
