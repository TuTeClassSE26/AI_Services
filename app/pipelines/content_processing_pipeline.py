"""Normalize student answers and teacher references into processed content."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from app.core.exceptions import PermanentJobError, RetryableJobError
from app.schemas.content_processing import (
    AttachmentKind,
    AttachmentProcessingStatus,
    AttachmentRole,
    AttachmentSummary,
    ContentProcessRequested,
    ProcessedAnswer,
    ProcessedAttachment,
    ProcessedContent,
    ProcessedFileAttachment,
    SourceAnswer,
    SourceAttachment,
)
from app.schemas.exam_imports import ObjectStorageReference
from app.schemas.teacher_reference import (
    ExtractedTeacherReference,
    ExtractTeacherReferenceRequest,
    ExtractTeacherReferenceResponse,
)
from app.services.content_processing.document_processor import DocumentProcessor
from app.services.content_processing.image_processor import ImageProcessor
from app.services.content_processing.s3_store import ContentProcessingStore

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ContentProcessPipelineResult:
    """Pipeline output: canonical artifact plus the S3 pointer for events."""

    processed: ProcessedContent
    processed_ref: ObjectStorageReference
    attachment_summaries: tuple[AttachmentSummary, ...]


class ContentProcessingPipeline:
    """Copy answer text, process each attachment, persist ``processed.json``.

    Per-attachment Mathpix failures become ``ocrFailed`` and do not fail the
    job. S3 outages while downloading or writing artifacts still fail the job
    so the worker can retry.
    """

    def __init__(
        self,
        store: ContentProcessingStore,
        image_processor: ImageProcessor,
        document_processor: DocumentProcessor,
        *,
        max_concurrency: int = 3,
        bucket: str | None = None,
    ) -> None:
        self._store = store
        self._image_processor = image_processor
        self._document_processor = document_processor
        self._max_concurrency = max(1, max_concurrency)
        self._bucket = bucket

    async def run(self, job: ContentProcessRequested) -> ContentProcessPipelineResult:
        """Process student (and optional teacher) content for ``job``.

        Args:
            job: Command payload. Bytes stay in object storage.

        Returns:
            Stored processed content and per-attachment summaries.

        Raises:
            PermanentJobError: Invalid payload that cannot succeed on retry.
            RetryableJobError: Transient object-storage failure.
        """
        logger.info(
            "Content processing started job_id=%s attempt_id=%s question_id=%s "
            "student_attachments=%s teacher_attachments=%s",
            job.job_id,
            job.attempt_id,
            job.question_id,
            len(job.student_answer.attachments),
            len(job.teacher_reference.attachments) if job.teacher_reference else 0,
        )
        student = await self._process_answer(
            job.job_id, AttachmentRole.STUDENT, job.student_answer
        )
        teacher: ProcessedAnswer | None = None
        if job.teacher_reference is not None:
            teacher = await self._process_answer(
                job.job_id, AttachmentRole.TEACHER, job.teacher_reference
            )

        processed = ProcessedContent(
            job_id=job.job_id,
            assignment_id=job.assignment_id,
            question_id=job.question_id,
            attempt_id=job.attempt_id,
            student=student,
            teacher=teacher,
        )
        processed_ref = await self._store.save_processed(processed)
        summaries = _summaries(AttachmentRole.STUDENT, student) + (
            _summaries(AttachmentRole.TEACHER, teacher) if teacher is not None else ()
        )
        logger.info(
            "Content processing completed job_id=%s key=%s ready=%s ocr_failed=%s",
            job.job_id,
            processed_ref.key,
            sum(
                1
                for item in summaries
                if item.status == AttachmentProcessingStatus.READY
            ),
            sum(
                1
                for item in summaries
                if item.status == AttachmentProcessingStatus.OCR_FAILED
            ),
        )
        return ContentProcessPipelineResult(
            processed=processed,
            processed_ref=processed_ref,
            attachment_summaries=summaries,
        )

    async def extract_teacher_reference(
        self, request: ExtractTeacherReferenceRequest
    ) -> ExtractTeacherReferenceResponse:
        """Extract an authorized reference without creating a student attempt.

        Only complete OCR drafts expose generation-ready text. Backend must
        compare the echoed revision and obtain teacher approval before saving it.
        """
        for attachment in request.teacher_reference.attachments:
            if attachment.source.bucket not in (None, self._bucket):
                raise PermanentJobError(
                    "Attachment bucket does not match configured storage"
                )
        teacher = await self._process_answer(
            request.job_id, AttachmentRole.TEACHER, request.teacher_reference
        )
        ready = all(
            item.status == AttachmentProcessingStatus.READY
            and item.mmd
            and item.mmd.strip()
            for item in teacher.attachments
        )
        parts = [teacher.text.strip()] + [
            item.mmd.strip()
            for item in teacher.attachments
            if item.mmd and item.mmd.strip()
        ]
        raw_solution = "\n\n".join(part for part in parts if part) if ready else None
        content = ExtractedTeacherReference(
            job_id=request.job_id,
            assignment_id=request.assignment_id,
            question_id=request.question_id,
            reference_version=request.reference_version,
            status="ready" if ready else "reviewRequired",
            teacher_reference=teacher,
            raw_solution=raw_solution,
        )
        processed = await self._store.save_teacher_reference(content)
        return ExtractTeacherReferenceResponse(
            **content.model_dump(), processed=processed
        )

    async def load_processed(self, job_id: UUID) -> ProcessedContent | None:
        """Return stored processed JSON for ``job_id``, if present."""
        return await self._store.load_processed(job_id)

    async def load_teacher_reference(
        self, job_id: UUID
    ) -> ExtractedTeacherReference | None:
        """Return stored teacher reference JSON for ``job_id``, if present."""
        return await self._store.load_teacher_reference(job_id)

    async def _process_answer(
        self,
        job_id: UUID,
        role: AttachmentRole,
        answer: SourceAnswer,
    ) -> ProcessedAnswer:
        ordered = sorted(answer.attachments, key=lambda item: item.order_index)
        semaphore = asyncio.Semaphore(self._max_concurrency)

        async def _one(attachment: SourceAttachment) -> ProcessedAttachment:
            async with semaphore:
                return await self._process_attachment(job_id, role, attachment)

        attachments = list(await asyncio.gather(*[_one(item) for item in ordered]))
        attachments.sort(key=lambda item: item.order_index)
        return ProcessedAnswer(text=answer.text, attachments=attachments)

    async def _process_attachment(
        self,
        job_id: UUID,
        role: AttachmentRole,
        attachment: SourceAttachment,
    ) -> ProcessedAttachment:
        logger.info(
            "Processing attachment job_id=%s attachment_id=%s role=%s kind=%s "
            "order_index=%s key=%s",
            job_id,
            attachment.attachment_id,
            role.value,
            attachment.kind.value,
            attachment.order_index,
            attachment.source.key,
        )
        try:
            original_bytes = await self._store.get_object(attachment.source.key)
        except RetryableJobError:
            raise
        except PermanentJobError as error:
            logger.warning(
                "Original attachment missing job_id=%s attachment_id=%s error=%s",
                job_id,
                attachment.attachment_id,
                error,
            )
            return _failed_from_download(attachment, error, self._bucket)

        if attachment.kind == AttachmentKind.IMAGE:
            return await self._image_processor.process(
                job_id=job_id,
                role=role,
                attachment=attachment,
                original_bytes=original_bytes,
                bucket=self._bucket,
            )
        return await self._document_processor.process(
            job_id=job_id,
            role=role,
            attachment=attachment,
            original_bytes=original_bytes,
            bucket=self._bucket,
        )


def _summaries(
    role: AttachmentRole, answer: ProcessedAnswer
) -> tuple[AttachmentSummary, ...]:
    return tuple(
        AttachmentSummary(
            attachment_id=item.attachment_id,
            role=role,
            status=item.status,
        )
        for item in answer.attachments
    )


def _failed_from_download(
    attachment: SourceAttachment,
    error: Exception,
    bucket: str | None,
) -> ProcessedAttachment:
    original = ObjectStorageReference(
        key=attachment.source.key,
        bucket=attachment.source.bucket or bucket,
        etag=attachment.source.etag,
        content_type=attachment.content_type or attachment.source.content_type,
    )
    kind: Literal["image", "pdf", "docx"]
    if attachment.kind == AttachmentKind.DOCX:
        kind = "docx"
    elif attachment.kind == AttachmentKind.PDF:
        kind = "pdf"
    else:
        kind = "image"
    return ProcessedFileAttachment(
        attachment_id=attachment.attachment_id,
        order_index=attachment.order_index,
        kind=kind,
        status=AttachmentProcessingStatus.OCR_FAILED,
        original=original,
        file_name=attachment.file_name,
        content_type=attachment.content_type or attachment.source.content_type,
        error_code=type(error).__name__,
        error_message=str(error) or "Original attachment could not be loaded",
    )
