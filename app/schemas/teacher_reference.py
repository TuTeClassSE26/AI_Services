"""Internal extraction contract independent of student submissions."""

from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.common import APIModel
from app.schemas.content_processing import ProcessedAnswer, SourceAnswer
from app.schemas.exam_imports import ObjectStorageReference


class ExtractTeacherReferenceRequest(APIModel):
    """Backend authorizes all originals and supplies a new job per revision."""

    job_id: UUID
    assignment_id: UUID
    question_id: UUID
    reference_version: int = Field(ge=1)
    teacher_reference: SourceAnswer

    @model_validator(mode="after")
    def validate_reference(self) -> "ExtractTeacherReferenceRequest":
        """Reject unsupported formats or inconsistent teacher reference metadata."""
        for identity in (self.job_id, self.assignment_id, self.question_id):
            if identity.int == 0:
                raise ValueError("Entity identities must not be empty UUIDs")
        answer = self.teacher_reference
        if not answer.text.strip() and not answer.attachments:
            raise ValueError("Teacher reference must contain text or attachments")
        for field in ("attachment_id", "order_index"):
            values = [getattr(item, field) for item in answer.attachments]
            if len(values) != len(set(values)):
                raise ValueError(f"Duplicate attachment {field}")
        if any(item.attachment_id.int == 0 for item in answer.attachments):
            raise ValueError("Attachment identities must not be empty UUIDs")
        return self


class ExtractedTeacherReference(APIModel):
    """Durable OCR draft; partial output must be reviewed before generation."""

    schema_version: Literal[1] = 1
    job_id: UUID
    assignment_id: UUID
    question_id: UUID
    reference_version: int
    status: Literal["ready", "reviewRequired"]
    teacher_reference: ProcessedAnswer
    raw_solution: str | None


class ExtractTeacherReferenceResponse(ExtractedTeacherReference):
    """Versioned teacher OCR draft, attachment outcomes, and artifact reference."""

    processed: ObjectStorageReference
