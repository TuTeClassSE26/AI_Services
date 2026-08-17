"""Application-facing object storage service."""

from app.clients.s3_client import S3Client


class StorageService:
    """Retrieve source documents by S3 key."""

    def __init__(self, client: S3Client) -> None:
        self._client = client

    async def get_document(self, s3_key: str) -> bytes:
        """Retrieve a document in a future implementation milestone."""
        del s3_key
        raise NotImplementedError("Storage service is not implemented")
