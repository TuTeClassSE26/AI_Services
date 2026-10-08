"""Contracts for one-question AI edit jobs (vision + structured JSON)."""

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from pydantic import Field

from app.schemas.common import APIModel
from app.schemas.jobs import BaseJobMessage, JobType

QUESTION_EDIT_REQUESTED_ROUTING_KEY = "question.edit.requested.v1"
QUESTION_EDIT_COMPLETED_ROUTING_KEY = "question.edit.completed.v1"
QUESTION_EDIT_FAILED_ROUTING_KEY = "question.edit.failed.v1"

MAX_QUESTION_EDIT_IMAGES = 8
MAX_QUESTION_EDIT_PDF_PAGES = 2
MAX_QUESTION_EDIT_DOCX_CHARS = 6000


class QuestionEditChoiceSnapshot(APIModel):
    """One MCQ option in the teacher draft snapshot."""

    label: str | None = None
    content: str
    is_correct: bool = False
    order_index: int = 0
    option_id: UUID | None = None


class QuestionEditSnapshot(APIModel):
    """Current teacher draft sent with the edit request. Score is informational."""

    content: str
    question_type: str
    explanation: str | None = None
    score: float | None = None
    order_index: int | None = None
    choices: list[QuestionEditChoiceSnapshot] = Field(default_factory=list)


class QuestionEditRequested(BaseJobMessage):
    """Backend → AI command. Carries object keys, never image bytes."""

    job_type: Literal[JobType.QUESTION_EDIT] = JobType.QUESTION_EDIT
    edit_id: UUID
    question_id: UUID
    prompt: str
    snapshot: QuestionEditSnapshot
    image_keys: list[str] = Field(default_factory=list)
    preview_key: str | None = None
    page_number: int | None = None
    bucket: str | None = None


class QuestionEditChoiceProposal(APIModel):
    """One proposed MCQ option returned by the vision model."""

    label: str | None = None
    content: str
    is_correct: bool = False
    order_index: int = 0
    option_id: UUID | None = None


class QuestionEditProposal(APIModel):
    """Structured LLM output and the completed-event payload body."""

    content: str
    question_type: Literal["MCQ", "ESSAY"]
    explanation: str | None = None
    warning: str | None = None
    choices: list[QuestionEditChoiceProposal] = Field(default_factory=list)


class QuestionEditCompleted(APIModel):
    """AI → Backend: proposed PATCH-shaped JSON, no images."""

    schema_version: Literal[1] = 1
    event_id: UUID = Field(default_factory=uuid4)
    job_id: UUID
    edit_id: UUID
    question_id: UUID
    correlation_id: str | None = None
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    status: Literal["completed"] = "completed"
    result_json: QuestionEditProposal


class QuestionEditFailed(APIModel):
    """AI → Backend after retries are exhausted."""

    schema_version: Literal[1] = 1
    event_id: UUID = Field(default_factory=uuid4)
    job_id: UUID
    edit_id: UUID
    question_id: UUID
    correlation_id: str | None = None
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    status: Literal["failed"] = "failed"
    error_code: str
    error_message: str
