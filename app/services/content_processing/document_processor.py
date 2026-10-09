"""Process PDF/DOCX attachments with Mathpix ``/v3/pdf`` (MMD + figures only)."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Literal, Protocol
from uuid import UUID

from app.clients.mathpix_client import MathpixDocumentContentResult, MathpixFigure
from app.core.exceptions import PermanentJobError, RetryableJobError
from app.schemas.content_processing import (
    AttachmentKind,
    AttachmentProcessingStatus,
    AttachmentRole,
    ProcessedFigure,
    ProcessedFileAttachment,
    SourceAttachment,
)
from app.schemas.exam_imports import ObjectStorageReference

logger = logging.getLogger(__name__)

FigureUploader = Callable[
    [UUID, AttachmentRole, UUID, str, bytes, str],
    Awaitable[ObjectStorageReference],
]


class DocumentOcrClient(Protocol):
    """Document OCR dependency returning markdown and extracted figures."""

    async def process_document_content(
        self, content: bytes, file_name: str
    ) -> MathpixDocumentContentResult:
        """Process a PDF or DOCX attachment."""
        ...


class DocumentProcessor:
    """Convert one PDF/DOCX attachment into MMD plus extracted figures.

    Does not download or persist ``lines.json``. Exam-import geometry stays
    in the exam-import pipeline.

    Args:
        ocr: Mathpix (or test double) exposing ``process_document_content``.
        upload_figure: Persist extracted figure bytes.
    """

    def __init__(self, ocr: DocumentOcrClient, upload_figure: FigureUploader) -> None:
        self._ocr = ocr
        self._upload_figure = upload_figure

    async def process(
        self,
        *,
        job_id: UUID,
        role: AttachmentRole,
        attachment: SourceAttachment,
        original_bytes: bytes,
        bucket: str | None,
    ) -> ProcessedFileAttachment:
        """Process ``original_bytes`` for a ``pdf`` or ``docx`` attachment."""
        kind: Literal["pdf", "docx"] = (
            "docx" if attachment.kind == AttachmentKind.DOCX else "pdf"
        )
        original_ref = ObjectStorageReference(
            key=attachment.source.key,
            bucket=attachment.source.bucket or bucket,
            etag=attachment.source.etag,
            content_type=attachment.content_type or attachment.source.content_type,
        )
        try:
            result = await self._ocr.process_document_content(
                original_bytes,
                attachment.file_name,
            )
        except (PermanentJobError, RetryableJobError) as error:
            logger.warning(
                "Mathpix document OCR failed job_id=%s attachment_id=%s kind=%s "
                "error=%s",
                job_id,
                attachment.attachment_id,
                kind,
                error,
            )
            return _failed_file(attachment, kind, original_ref, error)

        if not isinstance(result, MathpixDocumentContentResult):
            logger.warning(
                "Document OCR returned unexpected type job_id=%s attachment_id=%s",
                job_id,
                attachment.attachment_id,
            )
            result = MathpixDocumentContentResult(
                pdf_id="",
                mmd="",
                mmd_zip=b"",
                figures=(),
            )

        figures = await self._store_figures(
            job_id=job_id,
            role=role,
            attachment_id=attachment.attachment_id,
            extracted=result.figures,
        )
        logger.info(
            "Mathpix document content succeeded job_id=%s attachment_id=%s "
            "kind=%s figures=%s mmd_chars=%s",
            job_id,
            attachment.attachment_id,
            kind,
            len(figures),
            len(result.mmd),
        )
        return ProcessedFileAttachment(
            attachment_id=attachment.attachment_id,
            order_index=attachment.order_index,
            kind=kind,
            status=AttachmentProcessingStatus.READY,
            original=original_ref,
            file_name=attachment.file_name,
            content_type=attachment.content_type or attachment.source.content_type,
            mmd=result.mmd,
            figures=figures,
        )

    async def _store_figures(
        self,
        *,
        job_id: UUID,
        role: AttachmentRole,
        attachment_id: UUID,
        extracted: tuple[MathpixFigure, ...],
    ) -> list[ProcessedFigure]:
        stored: list[ProcessedFigure] = []
        for figure in extracted:
            try:
                ref = await self._upload_figure(
                    job_id,
                    role,
                    attachment_id,
                    figure.filename,
                    figure.content,
                    figure.content_type,
                )
            except (PermanentJobError, RetryableJobError) as error:
                logger.warning(
                    "Figure upload failed job_id=%s attachment_id=%s filename=%s "
                    "error=%s",
                    job_id,
                    attachment_id,
                    figure.filename,
                    error,
                )
                continue
            stored.append(ProcessedFigure(filename=figure.filename, file=ref))
        return stored


def _failed_file(
    attachment: SourceAttachment,
    kind: Literal["pdf", "docx"],
    original: ObjectStorageReference,
    error: Exception,
) -> ProcessedFileAttachment:
    return ProcessedFileAttachment(
        attachment_id=attachment.attachment_id,
        order_index=attachment.order_index,
        kind=kind,
        status=AttachmentProcessingStatus.OCR_FAILED,
        original=original,
        file_name=attachment.file_name,
        content_type=attachment.content_type or attachment.source.content_type,
        error_code=type(error).__name__,
        error_message=str(error) or "Document OCR failed",
    )
