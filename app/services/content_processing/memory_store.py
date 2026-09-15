"""In-memory object storage for tests and local debug UIs."""

from __future__ import annotations

from app.core.exceptions import PermanentJobError


class InMemoryObjectStorage:
    """Dict-backed ``ObjectStorage`` that never talks to S3."""

    def __init__(self, objects: dict[str, bytes] | None = None) -> None:
        self.objects = dict(objects or {})

    async def get_object(self, s3_key: str) -> bytes:
        """Return bytes for ``s3_key`` or fail as a missing original."""
        if s3_key not in self.objects:
            raise PermanentJobError("S3 object not found")
        return self.objects[s3_key]

    async def get_object_if_exists(self, s3_key: str) -> bytes | None:
        """Return bytes when present, otherwise ``None``."""
        return self.objects.get(s3_key)

    async def put_bytes(self, s3_key: str, content: bytes, content_type: str) -> None:
        """Store ``content`` under ``s3_key``. ``content_type`` is ignored."""
        del content_type
        self.objects[s3_key] = content
