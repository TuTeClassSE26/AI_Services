"""OCR an image to page markdown and crop diagrams from Mathpix line_data.

Grading output is Mathpix page ``text`` plus crop figures — the same shape as
PDF/DOCX. ``line_data`` is used only to find diagrams to crop, not serialized.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Protocol
from uuid import UUID

from app.clients.mathpix_client import MathpixImageLine, MathpixImageResult
from app.core.exceptions import PermanentJobError, RetryableJobError
from app.schemas.content_processing import (
    AttachmentProcessingStatus,
    AttachmentRole,
    ProcessedFigure,
    ProcessedFileAttachment,
    SourceAttachment,
)
from app.schemas.exam_imports import ObjectStorageReference
from app.services.content_processing.image_crop import crop_png, image_size
from app.services.content_processing.image_geometry import polygon_to_aabb

logger = logging.getLogger(__name__)

DIAGRAM_LINE_TYPES = frozenset({"diagram", "chart"})

CropUploader = Callable[
    [UUID, AttachmentRole, UUID, str, bytes], Awaitable[ObjectStorageReference]
]


class ImageOcrClient(Protocol):
    """Image OCR dependency returning markdown and diagram geometry."""

    async def process_image(
        self, content: bytes, content_type: str | None = None
    ) -> MathpixImageResult:
        """Process an image attachment."""
        ...


class ImageProcessor:
    """OCR one image attachment into markdown plus cropped diagram figures.

    Args:
        ocr: Mathpix (or test double) exposing ``process_image``.
        upload_crop: Persist PNG bytes and return an object-storage reference.
        padding_px: Extra pixels around the polygon AABB before cropping.
    """

    def __init__(
        self,
        ocr: ImageOcrClient,
        upload_crop: CropUploader,
        *,
        padding_px: int = 12,
    ) -> None:
        self._ocr = ocr
        self._upload_crop = upload_crop
        self._padding_px = padding_px

    async def process(
        self,
        *,
        job_id: UUID,
        role: AttachmentRole,
        attachment: SourceAttachment,
        original_bytes: bytes,
        bucket: str | None,
    ) -> ProcessedFileAttachment:
        """OCR ``original_bytes`` and return ``mmd`` plus diagram crops.

        Mathpix failures become ``ocrFailed`` with the original reference kept.
        Missing diagrams never fail the attachment.
        """
        original_ref = ObjectStorageReference(
            key=attachment.source.key,
            bucket=attachment.source.bucket or bucket,
            etag=attachment.source.etag,
            content_type=attachment.content_type or attachment.source.content_type,
        )
        try:
            result = await self._ocr.process_image(
                original_bytes,
                attachment.content_type or attachment.source.content_type,
            )
        except (PermanentJobError, RetryableJobError) as error:
            logger.warning(
                "Mathpix image OCR failed job_id=%s attachment_id=%s kind=image "
                "error=%s",
                job_id,
                attachment.attachment_id,
                error,
            )
            return _failed_image(attachment, original_ref, error)

        if not isinstance(result, MathpixImageResult):
            result = MathpixImageResult(
                text="",
                latex=None,
                confidence=None,
                line_data=(),
            )

        logger.info(
            "Mathpix image OCR succeeded job_id=%s attachment_id=%s kind=image "
            "confidence=%s line_data=%s",
            job_id,
            attachment.attachment_id,
            result.confidence,
            len(result.line_data),
        )
        figures = await self._crop_diagrams(
            job_id=job_id,
            role=role,
            attachment_id=attachment.attachment_id,
            original_bytes=original_bytes,
            result=result,
        )
        page_md = (result.text or "").strip() or (result.latex or "").strip()
        mmd = compose_mmd_with_figures(page_md, figures)
        logger.info(
            "Image markdown composed job_id=%s attachment_id=%s mmd_chars=%s "
            "figures=%s",
            job_id,
            attachment.attachment_id,
            len(mmd),
            len(figures),
        )
        return ProcessedFileAttachment(
            attachment_id=attachment.attachment_id,
            order_index=attachment.order_index,
            kind="image",
            status=AttachmentProcessingStatus.READY,
            original=original_ref,
            file_name=attachment.file_name,
            content_type=attachment.content_type or attachment.source.content_type,
            mmd=mmd or None,
            figures=figures,
            confidence=result.confidence,
        )

    async def _crop_diagrams(
        self,
        *,
        job_id: UUID,
        role: AttachmentRole,
        attachment_id: UUID,
        original_bytes: bytes,
        result: MathpixImageResult,
    ) -> list[ProcessedFigure]:
        try:
            width, height = image_size(original_bytes)
        except OSError:
            logger.warning(
                "Could not read original image size job_id=%s attachment_id=%s",
                job_id,
                attachment_id,
            )
            width, height = None, None

        diagrams = [
            line
            for line in result.line_data
            if line.line_type.strip().lower() in DIAGRAM_LINE_TYPES
        ]
        diagrams.sort(key=_reading_order_key)
        figures: list[ProcessedFigure] = []
        for index, line in enumerate(diagrams, start=1):
            figure = await self._crop_one(
                job_id=job_id,
                role=role,
                attachment_id=attachment_id,
                original_bytes=original_bytes,
                line=line,
                index=index,
                image_width=width,
                image_height=height,
            )
            if figure is not None:
                figures.append(figure)
        return figures

    async def _crop_one(
        self,
        *,
        job_id: UUID,
        role: AttachmentRole,
        attachment_id: UUID,
        original_bytes: bytes,
        line: MathpixImageLine,
        index: int,
        image_width: int | None,
        image_height: int | None,
    ) -> ProcessedFigure | None:
        filename = f"diagram_{index:02d}.png"
        rect = polygon_to_aabb(
            line.polygon,
            padding=self._padding_px,
            image_width=image_width,
            image_height=image_height,
        )
        if rect is None:
            logger.warning(
                "Diagram crop skipped; empty polygon job_id=%s attachment_id=%s "
                "filename=%s",
                job_id,
                attachment_id,
                filename,
            )
            return None
        try:
            png = crop_png(original_bytes, rect)
        except OSError as error:
            logger.warning(
                "Diagram crop failed job_id=%s attachment_id=%s filename=%s error=%s",
                job_id,
                attachment_id,
                filename,
                error,
            )
            return None
        if not png:
            logger.warning(
                "Diagram crop produced no bytes job_id=%s attachment_id=%s filename=%s",
                job_id,
                attachment_id,
                filename,
            )
            return None
        try:
            crop_ref = await self._upload_crop(
                job_id, role, attachment_id, filename.removesuffix(".png"), png
            )
        except (PermanentJobError, RetryableJobError) as error:
            logger.warning(
                "Diagram crop upload failed job_id=%s attachment_id=%s filename=%s "
                "error=%s",
                job_id,
                attachment_id,
                filename,
                error,
            )
            return None
        logger.info(
            "Diagram crop stored job_id=%s attachment_id=%s filename=%s key=%s",
            job_id,
            attachment_id,
            filename,
            crop_ref.key,
        )
        return ProcessedFigure(filename=filename, file=crop_ref)


def compose_mmd_with_figures(page_md: str, figures: list[ProcessedFigure]) -> str:
    """Return Mathpix page markdown with crop image tags appended if missing."""
    body = page_md.strip()
    extras = [
        f"![]({figure.filename})"
        for figure in figures
        if f"![]({figure.filename})" not in body
    ]
    if not extras:
        return body
    if not body:
        return "\n\n".join(extras)
    return body + "\n\n" + "\n\n".join(extras)


def _reading_order_key(line: MathpixImageLine) -> tuple[float, float]:
    if not line.polygon:
        return (0.0, 0.0)
    ys = [point[1] for point in line.polygon]
    xs = [point[0] for point in line.polygon]
    return (min(ys), min(xs))


def _failed_image(
    attachment: SourceAttachment,
    original: ObjectStorageReference,
    error: Exception,
) -> ProcessedFileAttachment:
    return ProcessedFileAttachment(
        attachment_id=attachment.attachment_id,
        order_index=attachment.order_index,
        kind="image",
        status=AttachmentProcessingStatus.OCR_FAILED,
        original=original,
        file_name=attachment.file_name,
        content_type=attachment.content_type or attachment.source.content_type,
        error_code=type(error).__name__,
        error_message=str(error) or "Image OCR failed",
    )
