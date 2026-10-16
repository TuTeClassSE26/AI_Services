"""Persist successful GPT structure batches so job retry does not re-call them."""

from __future__ import annotations

import json
import logging
from typing import Protocol
from uuid import UUID

from app.core.exceptions import PermanentJobError, RetryableJobError
from app.schemas.exam_imports import StructuredQuestion
from app.services.exam_import.artifact_keys import (
    DEFAULT_ARTIFACT_PREFIX,
    build_gpt_structure_batch_key,
)

logger = logging.getLogger(__name__)


class CheckpointStorage(Protocol):
    """Read and write checkpoint bytes through object storage."""

    async def get_object(self, s3_key: str) -> bytes:
        """Fetch checkpoint bytes for an existing key."""
        ...

    async def put_bytes(self, s3_key: str, content: bytes, content_type: str) -> None:
        """Persist checkpoint bytes under the given key."""
        ...


class GptBatchCheckpoint(Protocol):
    """Load/save structured questions for one GPT batch fingerprint."""

    async def load(
        self,
        job_id: UUID,
        fingerprint: str,
    ) -> list[StructuredQuestion] | None:
        """Load a saved batch checkpoint when one exists."""
        ...

    async def save(
        self,
        job_id: UUID,
        fingerprint: str,
        questions: list[StructuredQuestion],
    ) -> None:
        """Persist the current batch checkpoint."""
        ...


class InMemoryGptBatchCheckpoint:
    """Process-local store for unit tests."""

    def __init__(self) -> None:
        self._items: dict[tuple[str, str], list[StructuredQuestion]] = {}

    async def load(
        self,
        job_id: UUID,
        fingerprint: str,
    ) -> list[StructuredQuestion] | None:
        """Load a saved batch checkpoint when one exists."""
        cached = self._items.get((str(job_id), fingerprint))
        if cached is None:
            return None
        return list(cached)

    async def save(
        self,
        job_id: UUID,
        fingerprint: str,
        questions: list[StructuredQuestion],
    ) -> None:
        """Persist the current batch checkpoint."""
        self._items[(str(job_id), fingerprint)] = list(questions)


class S3GptBatchCheckpoint:
    """Store GPT batch JSON under imports/{jobId}/gpt-structure/{fingerprint}.json."""

    def __init__(
        self,
        s3_client: CheckpointStorage,
        *,
        artifact_prefix: str = DEFAULT_ARTIFACT_PREFIX,
    ) -> None:
        self._s3 = s3_client
        self._artifact_prefix = artifact_prefix

    async def load(
        self,
        job_id: UUID,
        fingerprint: str,
    ) -> list[StructuredQuestion] | None:
        """Load a saved batch checkpoint when one exists."""
        key = build_gpt_structure_batch_key(
            job_id, fingerprint, artifact_prefix=self._artifact_prefix
        )
        getter = getattr(self._s3, "get_object_if_exists", None)
        try:
            if callable(getter):
                raw = await getter(key)
            else:
                raw = await self._s3.get_object(key)
        except (PermanentJobError, RetryableJobError) as error:
            if "NoSuchKey" in str(error) or "status=404" in str(error):
                return None
            logger.warning(
                "GPT batch checkpoint load failed job_id=%s key=%s error=%s",
                job_id,
                key,
                error,
            )
            return None
        if not raw:
            return None
        try:
            payload = json.loads(raw.decode("utf-8"))
            items = payload.get("questions") if isinstance(payload, dict) else None
            if not isinstance(items, list):
                return None
            return [StructuredQuestion.model_validate(item) for item in items]
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            logger.warning("GPT batch checkpoint corrupt job_id=%s key=%s", job_id, key)
            return None

    async def save(
        self,
        job_id: UUID,
        fingerprint: str,
        questions: list[StructuredQuestion],
    ) -> None:
        """Persist the current batch checkpoint."""
        key = build_gpt_structure_batch_key(
            job_id, fingerprint, artifact_prefix=self._artifact_prefix
        )
        body = json.dumps(
            {"questions": [question.model_dump(mode="json") for question in questions]},
            ensure_ascii=False,
        ).encode("utf-8")
        try:
            await self._s3.put_bytes(key, body, "application/json")
        except (PermanentJobError, RetryableJobError) as error:
            logger.warning(
                "GPT batch checkpoint save failed job_id=%s key=%s error=%s",
                job_id,
                key,
                error,
            )
            return
        logger.info(
            "GPT batch checkpoint saved job_id=%s fingerprint=%s questions=%s",
            job_id,
            fingerprint,
            len(questions),
        )
