"""Contracts for content-processing commands, artifacts, and events.

See ``AI_Services/docs/CONTENT_PROCESSING.md``. RabbitMQ carries metadata and
object references only — never image or PDF bytes.
"""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID, uuid4

from pydantic import Field

from app.schemas.common import APIModel
from app.schemas.exam_imports import ObjectStorageReference
from app.schemas.jobs import BaseJobMessage, JobType

CONTENT_PROCESS_REQUESTED_ROUTING_KEY = "content.process.requested.v1"
CONTENT_PROCESS_COMPLETED_ROUTING_KEY = "content.process.completed.v1"
CONTENT_PROCESS_FAILED_ROUTING_KEY = "content.process.failed.v1"


class AttachmentKind(StrEnum):
    """Supported text, image, PDF, and DOCX attachment formats."""

    IMAGE = "image"
    PDF = "pdf"
    DOCX = "docx"


class AttachmentRole(StrEnum):
    """Whether an attachment belongs to student work or a teacher reference."""

    STUDENT = "student"
    TEACHER = "teacher"


class AttachmentProcessingStatus(StrEnum):
    """Recognition outcome distinguishing success from partial failure."""

    READY = "ready"
    OCR_FAILED = "ocrFailed"


class SourceAttachment(APIModel):
    """One original file belonging to a student answer or teacher reference."""

    attachment_id: UUID
    order_index: int = Field(ge=0)
    kind: AttachmentKind
    source: ObjectStorageReference
    file_name: str = Field(min_length=1)
    content_type: str | None = None


class SourceAnswer(APIModel):
    """Plain text plus an ordered attachment list. Types are not interleaved."""

    text: str = ""
    attachments: list[SourceAttachment] = Field(default_factory=list)


class ContentProcessRequested(BaseJobMessage):
    """BE → AI command published when a teacher asks AI to help grade."""

    job_type: Literal[JobType.CONTENT_PROCESS] = JobType.CONTENT_PROCESS
    assignment_id: UUID
    question_id: UUID
    attempt_id: UUID
    student_answer: SourceAnswer
    teacher_reference: SourceAnswer | None = None


class ProcessedFigure(APIModel):
    """One figure extracted from Mathpix or cropped from an original image."""

    filename: str = Field(min_length=1)
    file: ObjectStorageReference


class ProcessedFileAttachment(APIModel):
    """One processed attachment. Sequence lives in ``mmd`` plus ``figures``.

    Images use Mathpix ``/v3/text`` page markdown. PDF/DOCX use ``/v3/pdf`` MMD.
    ``line_data`` / polygons stay inside the worker for cropping and are not
    serialized for grading.
    """

    attachment_id: UUID
    order_index: int = Field(ge=0)
    kind: Literal["image", "pdf", "docx"]
    status: AttachmentProcessingStatus
    original: ObjectStorageReference
    file_name: str = Field(min_length=1)
    content_type: str | None = None
    mmd: str | None = None
    figures: list[ProcessedFigure] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0, le=1)
    error_code: str | None = None
    error_message: str | None = None


ProcessedAttachment = ProcessedFileAttachment


class ProcessedAnswer(APIModel):
    """Normalized answer: untouched text plus processed attachments."""

    text: str = ""
    attachments: list[ProcessedAttachment] = Field(default_factory=list)


class ProcessedContent(APIModel):
    """Canonical artifact stored at ``content/{jobId}/processed.json``."""

    schema_version: Literal[1] = 1
    job_id: UUID
    assignment_id: UUID
    question_id: UUID
    attempt_id: UUID
    student: ProcessedAnswer
    teacher: ProcessedAnswer | None = None
    processing_version: str = "content-process-v2"


class AttachmentSummary(APIModel):
    """Per-file outcome on the completed event (no artifact bytes)."""

    attachment_id: UUID
    role: AttachmentRole
    status: AttachmentProcessingStatus


class BaseContentProcessEvent(APIModel):
    """Versioned identity and timing shared by content-processing events."""

    schema_version: Literal[1] = 1
    event_id: UUID = Field(default_factory=uuid4)
    job_id: UUID
    correlation_id: str | None = None
    assignment_id: UUID
    question_id: UUID
    attempt_id: UUID
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ContentProcessCompleted(BaseContentProcessEvent):
    """Published even when some attachments are ``ocrFailed``."""

    processed: ObjectStorageReference
    attachment_summaries: list[AttachmentSummary] = Field(default_factory=list)


class ContentProcessFailed(BaseContentProcessEvent):
    """Published only when the job cannot run (not per-file OCR failure)."""

    status: Literal["failed"] = "failed"
    error_code: str = Field(min_length=1)
    error_message: str = Field(min_length=1)
    retryable: bool = False
