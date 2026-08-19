"""Load exam source documents from S3 and build deterministic artifact keys."""

from pathlib import PurePath
from typing import Protocol
from uuid import UUID

from app.core.exceptions import PermanentJobError, RetryableJobError
from app.schemas.exam_imports import ExamImportRequested, SourceDocumentType
from app.services.exam_import_stages import SourceDocument

_ARTIFACT_PREFIX = "imports"
_SOURCE_TYPE_BY_EXTENSION = {
    ".docx": SourceDocumentType.DOCX,
    ".pdf": SourceDocumentType.PDF,
}
_CONTENT_TYPES_BY_SOURCE_TYPE = {
    SourceDocumentType.DOCX: frozenset(
        {
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        }
    ),
    SourceDocumentType.PDF: frozenset({"application/pdf"}),
}


class S3Downloader(Protocol):
    """Provider-neutral interface for downloading one S3 object as bytes."""

    async def get_object(self, s3_key: str) -> bytes:
        """Download an object without exposing an AWS SDK response."""
        ...


class S3SourceLoader:
    """Load an exam source into memory through an injected S3 downloader.

    Args:
        s3_client: Client responsible for downloading bytes and translating
            provider-specific failures into application exceptions.
    """

    def __init__(self, s3_client: S3Downloader) -> None:
        self._s3_client = s3_client

    async def load(self, job: ExamImportRequested) -> SourceDocument:
        """Download and validate the source described by an exam import job.

        Args:
            job: Validated command containing the source key, declared type,
                and original file name.

        Returns:
            The original file bytes and provider-neutral source metadata.

        Raises:
            PermanentJobError: Source metadata is invalid, the object does not
                exist, or the downloaded object is empty.
            RetryableJobError: The download times out or loses its connection.
        """
        source_type = _validate_source_metadata(job)

        try:
            content = await self._s3_client.get_object(job.source.key)
        except (PermanentJobError, RetryableJobError):
            raise
        except FileNotFoundError as error:
            raise PermanentJobError("Source object does not exist") from error
        except (TimeoutError, ConnectionError) as error:
            raise RetryableJobError(
                "Source object download failed temporarily"
            ) from error

        if not content:
            raise PermanentJobError("Source object is empty")

        return SourceDocument(
            content=content,
            source_type=source_type,
            file_name=job.original_file_name,
        )


def build_preview_key(job_id: UUID) -> str:
    """Return the idempotent canonical-preview key for an import job.

    Args:
        job_id: Stable exam import job identifier.

    Returns:
        A key under the job artifact prefix that never targets the original.
    """
    return f"{_build_job_prefix(job_id)}/preview.pdf"


def build_page_image_key(job_id: UUID, page_number: int) -> str:
    """Return the idempotent PNG key for one 1-based preview page.

    Args:
        job_id: Stable exam import job identifier.
        page_number: One-based page number.

    Returns:
        A zero-padded page image key under the job artifact prefix.

    Raises:
        ValueError: ``page_number`` is less than one.
    """
    if page_number < 1:
        raise ValueError("page_number must be at least 1")

    return f"{_build_job_prefix(job_id)}/pages/{page_number:04d}.png"


def build_result_key(job_id: UUID) -> str:
    """Return the idempotent structured-result key for an import job.

    Args:
        job_id: Stable exam import job identifier.

    Returns:
        A key under the job artifact prefix that never targets the original.
    """
    return f"{_build_job_prefix(job_id)}/result.json"


def _build_job_prefix(job_id: UUID) -> str:
    return f"{_ARTIFACT_PREFIX}/{job_id}"


def _validate_source_metadata(job: ExamImportRequested) -> SourceDocumentType:
    if not job.source.key.strip():
        raise PermanentJobError("Source object key is missing")

    if not job.original_file_name.strip():
        raise PermanentJobError("Original file name is missing")

    extension = PurePath(job.original_file_name).suffix.lower()
    source_type = _SOURCE_TYPE_BY_EXTENSION.get(extension)
    if source_type is None:
        raise PermanentJobError(f"Unsupported source file extension: {extension}")

    if source_type != job.source_type:
        raise PermanentJobError(
            "Source file extension does not match the declared source type"
        )

    if job.source.content_type is not None:
        content_type = job.source.content_type.partition(";")[0].strip().lower()
        if content_type not in _CONTENT_TYPES_BY_SOURCE_TYPE[source_type]:
            raise PermanentJobError(
                "Source content type does not match the declared source type"
            )

    return source_type
