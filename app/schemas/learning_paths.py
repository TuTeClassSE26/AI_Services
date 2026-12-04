"""Learning path contracts.

The Backend plans the path deterministically (strategy per lesson, sessions,
activities, question picking). AI-Services only writes *content* for that plan:
flashcards per lesson and short session texts. Numbers are never computed here.

HTTP mirror: BackEnd/src/TuteClass.Application/Services/LearningPaths/Models/
LearningPathAiContracts.cs. Change both sides together.
"""

from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import APIModel
from app.schemas.jobs import BaseJobMessage, JobType


class StageStrategy(StrEnum):
    """Per-lesson strategy decided by the Backend planner."""

    REMEDIATE = "REMEDIATE"
    CONSOLIDATE = "CONSOLIDATE"
    EXTEND = "EXTEND"
    FINAL_TEST = "FINAL_TEST"


class LearningPathKnowledge(APIModel):
    """Knowledge node (yêu cầu cần đạt) under a lesson."""

    node_id: UUID
    name: str = Field(min_length=1)
    requirement: str | None = None


class LearningPathStageInput(APIModel):
    """One planned lesson stage that needs flashcards."""

    stage_key: str = Field(min_length=1)
    lesson_name: str = Field(min_length=1)
    chapter_name: str | None = None
    strategy: StageStrategy
    baseline_percent: float | None = None
    flashcard_count: int = Field(default=0, ge=0, le=30)
    knowledge: list[LearningPathKnowledge] = Field(default_factory=list)


class LearningPathSessionInput(APIModel):
    """One planned session; the AI may rename it and write its goal."""

    session_key: str = Field(min_length=1)
    stage_key: str = Field(min_length=1)
    order_index: int = Field(ge=1)
    activity_kinds: list[str] = Field(default_factory=list)


class LearningPathContentRequest(APIModel):
    """POST /api/v1/learning-paths/content body."""

    subject: str = Field(min_length=1)
    grade_level: str = ""
    learner_tier: str = "INSUFFICIENT_DATA"
    goal: str = "AUTO"
    stages: list[LearningPathStageInput] = Field(default_factory=list, max_length=25)
    sessions: list[LearningPathSessionInput] = Field(
        default_factory=list, max_length=200
    )


class LearningPathFlashcard(APIModel):
    """A flashcard bound to one knowledge node of its stage."""

    knowledge_node_id: UUID
    front: str = Field(min_length=1)
    back: str = Field(min_length=1)
    example: str | None = None
    common_mistake: str | None = None
    hint: str | None = None


class LearningPathStageContent(APIModel):
    """Flashcards written for one stage."""

    stage_key: str
    flashcards: list[LearningPathFlashcard] = Field(default_factory=list)


class LearningPathSessionText(APIModel):
    """Session title/goal rewritten for the student."""

    session_key: str
    title: str | None = None
    goal: str | None = None


class LearningPathContentResult(APIModel):
    """Response of POST /api/v1/learning-paths/content."""

    rationale: str | None = None
    stages: list[LearningPathStageContent] = Field(default_factory=list)
    sessions: list[LearningPathSessionText] = Field(default_factory=list)


# ── Hints: POST /api/v1/learning-paths/hints ───────────────────────────────


class HintQuestion(APIModel):
    """A quiz question that needs step-by-step hints (answer given so it can be avoided)."""

    question_key: str = Field(min_length=1)
    lesson_name: str = ""
    level: str = ""
    type: str = "MCQ"
    content: str = Field(min_length=1)
    options: list[str] = Field(default_factory=list)
    correct_options: list[str] = Field(default_factory=list)
    hint_count: int = Field(default=2, ge=1, le=3)


class LearningPathHintRequest(APIModel):
    """POST /api/v1/learning-paths/hints body."""

    subject: str = Field(min_length=1)
    grade_level: str = ""
    questions: list[HintQuestion] = Field(default_factory=list, max_length=60)


class HintItem(APIModel):
    """Hints for one question, weakest first."""

    question_key: str
    hints: list[str] = Field(default_factory=list)


class LearningPathHintResult(APIModel):
    """Response of POST /api/v1/learning-paths/hints."""

    items: list[HintItem] = Field(default_factory=list)


# ── Gap-fill questions: POST /api/v1/learning-paths/questions ──────────────


class CognitiveLevelName(StrEnum):
    """Backend CognitiveLevel names."""

    RECOGNIZE = "Recognize"
    UNDERSTAND = "Understand"
    APPLY = "Apply"
    APPLY_HIGH = "ApplyHigh"


class QuestionTarget(APIModel):
    """One requested question and the knowledge node it must test."""

    knowledge_node_id: UUID
    knowledge_name: str = Field(min_length=1)
    requirement: str | None = None


class QuestionSlot(APIModel):
    """Questions for one Backend activity at one level."""

    slot_key: str = Field(min_length=1)
    lesson_name: str = Field(min_length=1)
    chapter_name: str | None = None
    level: CognitiveLevelName
    targets: list[QuestionTarget] = Field(min_length=1, max_length=20)


class LearningPathQuestionRequest(APIModel):
    """POST /api/v1/learning-paths/questions body."""

    subject: str = Field(min_length=1)
    grade: int = Field(ge=1, le=12)
    slots: list[QuestionSlot] = Field(default_factory=list, max_length=20)


class GeneratedChoice(APIModel):
    """One MCQ choice."""

    label: str
    content: str


class LearningPathGeneratedQuestion(APIModel):
    """A verified MCQ bound to the knowledge node it was requested for."""

    knowledge_node_id: UUID
    stem: str
    choices: list[GeneratedChoice]
    correct_labels: list[str]
    solution: str | None = None


class QuestionSlotResult(APIModel):
    """Accepted questions for one slot."""

    slot_key: str
    questions: list[LearningPathGeneratedQuestion] = Field(default_factory=list)


class LearningPathQuestionResult(APIModel):
    """Response of POST /api/v1/learning-paths/questions."""

    slots: list[QuestionSlotResult] = Field(default_factory=list)


# ── LLM structured outputs (internal) ───────────────────────────────────────


class StageDraft(APIModel):
    """Structured LLM output for one stage."""

    flashcards: list[LearningPathFlashcard] = Field(default_factory=list)
    sessions: list[LearningPathSessionText] = Field(default_factory=list)


class HintBatchDraft(APIModel):
    """Structured LLM output for a batch of hint questions."""

    items: list[HintItem] = Field(default_factory=list)


class RationaleDraft(APIModel):
    """Structured LLM output for the teacher-facing rationale."""

    rationale: str


# ── Queue contract (reserved; HTTP is the active path) ──────────────────────


class LearningPathGenerationJob(BaseJobMessage):
    """Queue command carrying the same request as the HTTP endpoint."""

    job_type: Literal[JobType.LEARNING_PATH_GENERATE] = JobType.LEARNING_PATH_GENERATE
    learning_path_id: UUID
    request: LearningPathContentRequest
