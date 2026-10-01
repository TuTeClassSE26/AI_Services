"""Common RabbitMQ job contracts."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID, uuid4

from pydantic import Field

from app.schemas.common import APIModel


class JobType(StrEnum):
    EXAM_IMPORT = "ai.exam.import"
    CONTENT_PROCESS = "ai.content.process"
    QUESTION_EDIT = "ai.question.edit"
    ESSAY_GRADING = "ai.essay.grading"
    SUBMISSION_GRADING = "ai.submission.grading"
    DOCUMENT_PROCESS = "ai.document.process"
    EXERCISE_GENERATE = "ai.exercise.generate"
    ASSIGNMENT_GENERATE = "ai.assignment.generate"
    STUDENT_ANALYZE = "ai.student.analyze"
    LEARNING_PATH_GENERATE = "ai.learning_path.generate"
    DOCUMENT_SUMMARIZE = "ai.document.summarize"


class JobStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    RETRYING = "retrying"
    COMPLETED = "completed"
    FAILED = "failed"


class BaseJobMessage(APIModel):
    schema_version: Literal[1] = 1
    message_id: UUID = Field(default_factory=uuid4)
    job_id: UUID = Field(default_factory=uuid4)
    job_type: JobType
    correlation_id: str | None = None
    requested_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AIJobUpdate(APIModel):
    status: JobStatus
    error_message: str | None = None
