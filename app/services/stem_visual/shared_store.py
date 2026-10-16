"""Authorized immutable object storage and checksums for visual v2 operations."""

import hashlib
from typing import Protocol

from app.schemas.stem_visual import ArtifactRef, VisualGenerationRequested


class VisualByteStorage(Protocol):
    """Conditional byte storage needed for immutable commits and recovery."""

    async def get_object(self, s3_key: str) -> bytes:
        """Read stored bytes."""
        ...

    async def get_object_if_exists(self, s3_key: str) -> bytes | None:
        """Read optional committed bytes."""
        ...

    async def put_object_if_absent(
        self, s3_key: str, content: bytes, content_type: str
    ) -> bool:
        """Create only if absent."""
        ...


class SharedVisualStore:
    """Bind every object to an allowed profile and exact reserved prefix."""

    def __init__(
        self,
        storage: VisualByteStorage,
        profile: str = "stem-private-v1",
        max_bytes: int = 10 * 1024 * 1024,
    ) -> None:
        self.storage = storage
        self.profile = profile
        self.max_bytes = max_bytes

    def prefix(self, job: VisualGenerationRequested) -> str:
        """Return operation-specific immutable namespace."""
        return f"stem-visual/{job.operation_id}/{job.visual_id}/{job.visual_version}/"

    def validate_ref(self, ref: ArtifactRef, job: VisualGenerationRequested) -> None:
        """Reject arbitrary URLs, paths, profiles and foreign reservation objects."""
        prefixes = (
            self.prefix(job),
            f"stem-visual/snapshots/{job.question_id}/{job.question_version}/",
        )
        if (
            ref.storage_profile_id != self.profile
            or not ref.size_bytes
            or ref.size_bytes > self.max_bytes
            or not ref.object_key.startswith(prefixes)
            or any(c in ref.object_key for c in ("..", "\\", ":", "?", "#"))
        ):
            raise ValueError("Unauthorized visual artifact reference")

    async def read(self, ref: ArtifactRef, job: VisualGenerationRequested) -> bytes:
        """Verify size and raw bytes before interpreting content."""
        self.validate_ref(ref, job)
        raw = await self.storage.get_object(ref.object_key)
        if (
            len(raw) != ref.size_bytes
            or hashlib.sha256(raw).hexdigest() != ref.checksum_sha256
        ):
            raise ValueError("Artifact checksum/size mismatch")
        return raw

    async def commit(
        self,
        key: str,
        data: bytes,
        mime: str,
        dimensions: tuple[int, int] | None = None,
    ) -> ArtifactRef:
        """Conditionally create and read back bytes, failing closed on conflicts."""
        if not data or len(data) > self.max_bytes:
            raise ValueError("Artifact size outside limits")
        await self.storage.put_object_if_absent(key, data, mime)
        stored = await self.storage.get_object(key)
        if stored != data:
            raise ValueError("Immutable artifact conflict")
        return ArtifactRef(
            storage_profile_id=self.profile,
            object_key=key,
            mime_type=mime,
            checksum_sha256=hashlib.sha256(data).hexdigest(),
            size_bytes=len(data),
            dimensions=dimensions,
        )
