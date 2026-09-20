"""RabbitMQ handler that converts a DOCX object to a sibling PDF preview."""

import logging

from app.clients.s3_client import S3Client
from app.core.exceptions import PermanentJobError
from app.schemas.document_previews import DocumentPreviewRequested
from app.schemas.jobs import BaseJobMessage
from app.services.exam_import.preview_generator import PdfPreviewGenerator

logger = logging.getLogger(__name__)


class DocumentPreviewHandler:
    """Download a DOCX, convert with LibreOffice, and upload ``*.preview.pdf``."""

    def __init__(
        self,
        storage: S3Client,
        preview_generator: PdfPreviewGenerator,
    ) -> None:
        self._storage = storage
        self._preview_generator = preview_generator

    async def handle(self, job: DocumentPreviewRequested) -> None:
        """Convert ``source_key`` and write ``preview_key`` next to it."""
        logger.info(
            "document_preview: start job_id=%s source_key_len=%d",
            job.job_id,
            len(job.source_key),
        )
        content = await self._storage.get_object(job.source_key)
        if not content:
            raise PermanentJobError("Source DOCX is empty.")
        pdf_bytes = await self._preview_generator.convert_docx_to_pdf_bytes(content)
        await self._storage.put_bytes(
            job.preview_key,
            pdf_bytes,
            "application/pdf",
        )
        logger.info(
            "document_preview: done job_id=%s preview_bytes=%d",
            job.job_id,
            len(pdf_bytes),
        )

    async def handle_terminal_failure(
        self,
        job: BaseJobMessage,
        error: Exception,
    ) -> None:
        """Log exhausted retries. Preview URLs stay pending until a later retry."""
        if not isinstance(job, DocumentPreviewRequested):
            return
        logger.error(
            "document_preview: terminal failure job_id=%s error=%s",
            job.job_id,
            type(error).__name__,
        )
