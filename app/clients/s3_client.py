"""Thin AWS S3 client skeleton."""

from app.core.config import Settings


class S3Client:
    """Hold S3 settings; object operations are intentionally absent."""

    def __init__(self, settings: Settings) -> None:
        self._access_key_id = settings.aws_access_key_id
        self._secret_access_key = settings.aws_secret_access_key
        self._region = settings.aws_region
        self._bucket = settings.aws_s3_bucket

    async def get_object(self, s3_key: str) -> bytes:
        del s3_key
        raise NotImplementedError("S3 integration is not implemented")
