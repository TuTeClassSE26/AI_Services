"""Persist content-processing artifacts through an injected S3 uploader."""

from __future__ import annotations

import logging
from typing import Protocol
from uuid import UUID

from app.schemas.content_processing import (
    AttachmentRole,
    ProcessedContent,
)
from app.schemas.exam_imports import ObjectStorageReference
from app.schemas.teacher_reference import ExtractedTeacherReference
from app.services.content_processing.artifact_keys import (
    DEFAULT_ARTIFACT_PREFIX,
    build_crop_key,
    build_figure_key,
    build_processed_key,
    build_teacher_reference_key,
)

logger = logging.getLogger(__name__)

_CONTENT_TYPE_JSON = "application/json"
_CONTENT_TYPE_PNG = "image/png"


class ObjectStorage(Protocol):
    """Provider-neutral byte storage used by content processing."""

    async def get_object(self, s3_key: str) -> bytes:
        """Fetch the bytes for an existing S3 object."""
        ...

    async def get_object_if_exists(self, s3_key: str) -> bytes | None:
        """Fetch S3 object bytes when the key exists."""
        ...

    async def put_bytes(
        self,
        s3_key: str,
        content: bytes,
        content_type: str,
    ) -> None:
        """Store bytes under the requested artifact key."""
        ...


class ContentProcessingStore:
    """Upload crops, figures, and ``processed.json`` under ``content/{jobId}/``.

    Originals are never overwritten. Keys are deterministic for a given job id.
    """

    def __init__(
        self,
        storage: ObjectStorage,
        *,
        bucket: str | None,
        artifact_prefix: str = DEFAULT_ARTIFACT_PREFIX,
    ) -> None:
        self._storage = storage
        self._bucket = bucket
        self._prefix = artifact_prefix

    def processed_key(self, job_id: UUID) -> str:
        """Return the canonical processed.json object key."""
        return build_processed_key(job_id, self._prefix)

    def teacher_reference_key(self, job_id: UUID) -> str:
        """Return the canonical teacher-reference.json object key."""
        return build_teacher_reference_key(job_id, self._prefix)

    async def get_object(self, s3_key: str) -> bytes:
        """Download original or artifact bytes."""
        return await self._storage.get_object(s3_key)

    async def load_processed(self, job_id: UUID) -> ProcessedContent | None:
        """Return stored processed content, or ``None`` if missing."""
        raw = await self._storage.get_object_if_exists(self.processed_key(job_id))
        if raw is None:
            return None
        return ProcessedContent.model_validate_json(raw)

    async def save_processed(self, content: ProcessedContent) -> ObjectStorageReference:
        """Serialize and upload ``processed.json`` for ``content.job_id``."""
        key = self.processed_key(content.job_id)
        payload = content.model_dump_json(by_alias=True).encode("utf-8")
        await self._storage.put_bytes(key, payload, _CONTENT_TYPE_JSON)
        logger.info(
            "Stored processed content job_id=%s key=%s bytes=%s",
            content.job_id,
            key,
            len(payload),
        )
        return ObjectStorageReference(
            key=key,
            bucket=self._bucket,
            content_type=_CONTENT_TYPE_JSON,
        )

    async def load_teacher_reference(
        self, job_id: UUID
    ) -> ExtractedTeacherReference | None:
        """Return stored teacher reference content, or ``None`` if missing."""
        raw = await self._storage.get_object_if_exists(
            self.teacher_reference_key(job_id)
        )
        if raw is None:
            return None
        return ExtractedTeacherReference.model_validate_json(raw)

    async def save_teacher_reference(
        self, content: ExtractedTeacherReference
    ) -> ObjectStorageReference:
        """Serialize and upload ``teacher-reference.json`` for ``content.job_id``."""
        key = self.teacher_reference_key(content.job_id)
        payload = content.model_dump_json(by_alias=True).encode("utf-8")
        await self._storage.put_bytes(key, payload, _CONTENT_TYPE_JSON)
        logger.info(
            "Stored teacher reference content job_id=%s key=%s bytes=%s",
            content.job_id,
            key,
            len(payload),
        )
        return ObjectStorageReference(
            key=key,
            bucket=self._bucket,
            content_type=_CONTENT_TYPE_JSON,
        )

    async def save_crop(
        self,
        job_id: UUID,
        role: AttachmentRole,
        attachment_id: UUID,
        diagram_id: str,
        png: bytes,
    ) -> ObjectStorageReference:
        """Upload one diagram crop PNG."""
        key = build_crop_key(job_id, role, attachment_id, diagram_id, self._prefix)
        await self._storage.put_bytes(key, png, _CONTENT_TYPE_PNG)
        return ObjectStorageReference(
            key=key,
            bucket=self._bucket,
            content_type=_CONTENT_TYPE_PNG,
        )

    async def save_figure(
        self,
        job_id: UUID,
        role: AttachmentRole,
        attachment_id: UUID,
        filename: str,
        content: bytes,
        content_type: str,
    ) -> ObjectStorageReference:
        """Upload one Mathpix-extracted figure."""
        key = build_figure_key(job_id, role, attachment_id, filename, self._prefix)
        await self._storage.put_bytes(key, content, content_type)
        return ObjectStorageReference(
            key=key,
            bucket=self._bucket,
            content_type=content_type,
        )
