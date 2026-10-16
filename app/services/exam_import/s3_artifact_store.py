"""Persist exam import artifacts through an injected object-storage uploader."""

import logging
import time
from typing import Protocol
from uuid import UUID

from app.core.exceptions import PermanentJobError
from app.schemas.exam_imports import (
    ExamImportRequested,
    ExamImportResult,
    ObjectStorageReference,
)
from app.services.exam_import.artifact_keys import (
    DEFAULT_ARTIFACT_PREFIX,
    build_crop_key,
    build_figure_key,
    build_mathpix_lines_key,
    build_mathpix_mmd_key,
    build_mathpix_zip_key,
    build_page_image_key,
    build_preview_key,
    build_result_key,
    validate_artifact_prefix,
)
from app.services.exam_import.mathpix_processor import MathpixDocumentProcessor
from app.services.exam_import.media_crop import CroppedMedia
from app.services.exam_import_stages import PreviewDocument, StoredExamImportArtifacts

logger = logging.getLogger(__name__)

_CONTENT_TYPE_PDF = "application/pdf"
_CONTENT_TYPE_PNG = "image/png"
_CONTENT_TYPE_JSON = "application/json"
_CONTENT_TYPE_MMD = "text/markdown"
_CONTENT_TYPE_ZIP = "application/zip"


class ObjectStorageUploader(Protocol):
    """Provider-neutral interface for uploading bytes to object storage.

    Implementations own provider error translation into the application's
    permanent/retryable job taxonomy.
    """

    async def put_bytes(
        self,
        key: str,
        content: bytes,
        content_type: str,
        /,
    ) -> None:
        """Store bytes under the requested artifact key."""
        ...


class S3Uploader(Protocol):
    """Legacy upload protocol retained for keyword-call compatibility."""

    async def put_bytes(
        self,
        s3_key: str,
        content: bytes,
        content_type: str,
    ) -> None:
        """Store bytes under the requested artifact key."""
        ...


class S3ExamImportArtifactStore:
    """Store preview, page-image, and result artifacts under deterministic keys.

    This orchestration layer does not know about boto3, credentials, buckets,
    endpoints, or retry configuration. Those concerns belong to the injected
    storage adapter.
    """

    def __init__(
        self,
        s3_client: ObjectStorageUploader,
        *,
        artifact_prefix: str = DEFAULT_ARTIFACT_PREFIX,
        mathpix_processor: MathpixDocumentProcessor | None = None,
        keep_formula_crops: bool | None = None,
    ) -> None:
        self._uploader = s3_client
        self._mathpix_processor = mathpix_processor
        try:
            self._artifact_prefix = validate_artifact_prefix(artifact_prefix)
        except ValueError as error:
            raise PermanentJobError(
                "Invalid artifact-store deployment configuration: artifact prefix"
            ) from error
        if keep_formula_crops is None:
            from app.core.config import get_settings

            keep_formula_crops = get_settings().exam_import_keep_formula_crops
        self._keep_formula_crops = bool(keep_formula_crops)

    async def save(
        self,
        job: ExamImportRequested,
        preview: PreviewDocument,
        result: ExamImportResult,
        media_crops: list[CroppedMedia] | None = None,
    ) -> StoredExamImportArtifacts:
        """Validate, serialize once, upload sequentially, and return references."""
        started_at = time.monotonic()
        crops = media_crops or []
        logger.info(
            "exam_import_artifacts_save_started jobId=%s pageCount=%d cropCount=%d",
            job.job_id,
            preview.page_count if preview is not None else 0,
            len(crops),
        )

        _validate_preview_invariants(preview)
        _validate_result_invariants(job, result)
        result_json_bytes = _serialize_result_json(result)

        preview_key = build_preview_key(job.job_id, self._artifact_prefix)
        page_keys = tuple(
            build_page_image_key(job.job_id, page_number, self._artifact_prefix)
            for page_number in range(1, preview.page_count + 1)
        )
        result_key = build_result_key(job.job_id, self._artifact_prefix)

        await self._upload_bytes(
            job_id=job.job_id,
            artifact_type="preview",
            key=preview_key,
            content=preview.pdf_content,
            content_type=_CONTENT_TYPE_PDF,
        )
        for page_number, (page_key, image_bytes) in enumerate(
            zip(page_keys, preview.page_images, strict=True),
            start=1,
        ):
            await self._upload_bytes(
                job_id=job.job_id,
                artifact_type=f"pageImage:{page_number}",
                key=page_key,
                content=image_bytes,
                content_type=_CONTENT_TYPE_PNG,
            )
        uploaded_crop_bytes = 0
        for crop in crops:
            if crop.kind == "formula" and not self._keep_formula_crops:
                logger.debug(
                    "exam_import_formula_crop_skipped jobId=%s filename=%s",
                    job.job_id,
                    crop.filename,
                )
                continue
            crop_key = build_crop_key(
                job.job_id,
                crop.filename,
                self._artifact_prefix,
            )
            await self._upload_bytes(
                job_id=job.job_id,
                artifact_type=f"crop:{crop.filename}",
                key=crop_key,
                content=crop.png_bytes,
                content_type=_CONTENT_TYPE_PNG,
            )
            uploaded_crop_bytes += len(crop.png_bytes)
        await self._upload_bytes(
            job_id=job.job_id,
            artifact_type="result",
            key=result_key,
            content=result_json_bytes,
            content_type=_CONTENT_TYPE_JSON,
        )
        await self._save_mathpix_artifacts(job.job_id)

        total_size = (
            len(preview.pdf_content)
            + sum(map(len, preview.page_images))
            + uploaded_crop_bytes
            + len(result_json_bytes)
        )
        duration_ms = int((time.monotonic() - started_at) * 1000)
        logger.info(
            "exam_import_artifacts_save_completed jobId=%s pageCount=%d "
            "cropCount=%d totalSizeBytes=%d durationMs=%d",
            job.job_id,
            preview.page_count,
            len(crops),
            total_size,
            duration_ms,
        )

        return StoredExamImportArtifacts(
            preview=ObjectStorageReference(key=preview_key),
            result=ObjectStorageReference(key=result_key),
        )

    async def _upload_bytes(
        self,
        *,
        job_id: UUID,
        artifact_type: str,
        key: str,
        content: bytes,
        content_type: str,
    ) -> None:
        try:
            await self._uploader.put_bytes(
                key,
                content,
                content_type,
            )
        except Exception as error:
            logger.warning(
                "exam_import_artifact_upload_failed jobId=%s artifactType=%s "
                "key=%s sizeBytes=%d errorType=%s",
                job_id,
                artifact_type,
                key,
                len(content),
                type(error).__name__,
            )
            raise

        logger.debug(
            "exam_import_artifact_uploaded jobId=%s artifactType=%s "
            "key=%s sizeBytes=%d",
            job_id,
            artifact_type,
            key,
            len(content),
        )

    async def _save_mathpix_artifacts(self, job_id: UUID) -> None:
        result = (
            self._mathpix_processor.result
            if self._mathpix_processor is not None
            else None
        )
        if result is None:
            return
        await self._upload_bytes(
            job_id=job_id,
            artifact_type="mathpixMmd",
            key=build_mathpix_mmd_key(job_id, self._artifact_prefix),
            content=result.mmd.encode("utf-8"),
            content_type=_CONTENT_TYPE_MMD,
        )
        await self._upload_bytes(
            job_id=job_id,
            artifact_type="mathpixLines",
            key=build_mathpix_lines_key(job_id, self._artifact_prefix),
            content=result.lines_json,
            content_type=_CONTENT_TYPE_JSON,
        )
        await self._upload_bytes(
            job_id=job_id,
            artifact_type="mathpixZip",
            key=build_mathpix_zip_key(job_id, self._artifact_prefix),
            content=result.mmd_zip,
            content_type=_CONTENT_TYPE_ZIP,
        )
        for figure in result.figures:
            await self._upload_bytes(
                job_id=job_id,
                artifact_type=f"figure:{figure.filename}",
                key=build_figure_key(job_id, figure.filename, self._artifact_prefix),
                content=figure.content,
                content_type=figure.content_type,
            )


# Preserve the composition contract frozen for AI-H03.
S3ArtifactStore = S3ExamImportArtifactStore


def _validate_preview_invariants(preview: PreviewDocument) -> None:
    if preview is None or not preview.pdf_content:
        raise PermanentJobError("Preview PDF content must not be empty")
    if preview.page_count < 1:
        raise PermanentJobError("Preview page_count must be at least 1")
    if len(preview.page_images) != preview.page_count:
        raise PermanentJobError(
            f"Preview page_images count ({len(preview.page_images)}) does not match "
            f"declared page_count ({preview.page_count})"
        )
    for page_number, image_bytes in enumerate(preview.page_images, start=1):
        if not image_bytes:
            raise PermanentJobError(
                f"Preview page image {page_number} content is empty"
            )


def _validate_result_invariants(
    job: ExamImportRequested,
    result: ExamImportResult,
) -> None:
    if result is None:
        raise PermanentJobError("Exam import result must not be missing")
    if result.document_id != job.document_id:
        raise PermanentJobError(
            "Exam import result document_id does not match the requested document"
        )


def _serialize_result_json(result: ExamImportResult) -> bytes:
    try:
        return result.model_dump_json(by_alias=True).encode("utf-8")
    except Exception as error:
        raise PermanentJobError("Failed to serialize ExamImportResult") from error
