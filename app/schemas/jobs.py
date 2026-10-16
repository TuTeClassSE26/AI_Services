"""Common RabbitMQ job contracts."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID, uuid4

from pydantic import Field

from app.schemas.common import APIModel


class JobType(StrEnum):
    """Routing categories for asynchronous AI use cases."""

    EXAM_IMPORT = "ai.exam.import"
    CONTENT_PROCESS = "ai.content.process"
    ESSAY_GRADING = "ai.essay.grading"
    SUBMISSION_GRADING = "ai.submission.grading"
    QUESTION_EDIT = "ai.question.edit"
    DOCUMENT_PROCESS = "ai.document.process"
    EXERCISE_GENERATE = "ai.exercise.generate"
    ASSIGNMENT_GENERATE = "ai.assignment.generate"
    VISUAL_GENERATE = "ai.visual.generate"
    STUDENT_ANALYZE = "ai.student.analyze"
    LEARNING_PATH_GENERATE = "ai.learning_path.generate"
    DOCUMENT_SUMMARIZE = "ai.document.summarize"


class JobStatus(StrEnum):
    """Lifecycle states exchanged with Backend job tracking."""

    QUEUED = "queued"
    PROCESSING = "processing"
    RETRYING = "retrying"
    COMPLETED = "completed"
    FAILED = "failed"


class JobMessageEnvelope(APIModel):
    """Versioned queue identity, correlation, and request timestamp."""

    job_id: UUID | str | None = Field(default_factory=uuid4)
    schema_version: Literal[1] = 1
    message_id: UUID = Field(default_factory=uuid4)
    correlation_id: str | None = None
    requested_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class BaseJobMessage(JobMessageEnvelope):
    """Common job envelope with a required UUID job identity."""

    job_id: UUID = Field(default_factory=uuid4)
    job_type: JobType


class AIJobUpdate(APIModel):
    """Job status and optional failure description sent to Backend."""

    status: JobStatus
    error_message: str | None = None
