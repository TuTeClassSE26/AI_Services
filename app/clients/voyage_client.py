"""Timeout-bounded Voyage integration returning provider-neutral embedding vectors."""

import logging

import httpx

from app.core import ai_log
from app.core.config import Settings, get_settings
from app.core.exceptions import PermanentJobError, RetryableJobError

logger = logging.getLogger(__name__)


class VoyageClient:
    """Create embeddings without local retry loops or raw provider payload logs."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.api_key = self.settings.voyage_api_key
        self.model = self.settings.embedding_model or "voyage-4"
        self.base_url = "https://api.voyageai.com/v1"
        self.timeout = httpx.Timeout(60.0, connect=10.0)

    async def create_embeddings(
        self,
        texts: list[str],
        input_type: str | None = "document",
        truncation: bool = True,
    ) -> list[list[float]]:
        """Embed an ordered batch; never expose SDK or HTTP responses.

        Raises:
            PermanentJobError: Credentials or provider inputs are invalid.
            RetryableJobError: Network, rate limit, or provider output fails.
        """
        if not texts:
            return []
        with ai_log.capture(
            provider="voyage",
            operation="embeddings",
            model=self.model,
            request=ai_log.embedding_request(texts),
        ) as call:
            vectors = await self._embed(texts, input_type, truncation)
            if call:
                call.set_output(ai_log.vector_summary(vectors))
            return vectors

    async def _embed(
        self, texts: list[str], input_type: str | None, truncation: bool
    ) -> list[list[float]]:
        if not self.api_key:
            if self.settings.allow_mock_embedding:
                logger.warning("Using explicitly enabled mock embeddings")
                return [[0.0] * self.settings.embedding_dimension for _ in texts]
            raise PermanentJobError("Voyage credentials are not configured")

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    f"{self.base_url}/embeddings",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={
                        "input": texts,
                        "model": self.model,
                        "input_type": input_type,
                        "truncation": truncation,
                    },
                )
                response.raise_for_status()
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            if status in (408, 429) or status >= 500:
                raise RetryableJobError("Voyage temporarily unavailable") from error
            raise PermanentJobError("Voyage rejected embedding request") from error
        except httpx.RequestError as error:
            raise RetryableJobError("Voyage network request failed") from error

        try:
            items = sorted(response.json()["data"], key=lambda item: item["index"])
            if [item["index"] for item in items] != list(range(len(texts))):
                raise ValueError("Embedding indices do not match input batch")
            vectors = [[float(value) for value in item["embedding"]] for item in items]
            if any(
                len(vector) != self.settings.embedding_dimension for vector in vectors
            ):
                raise ValueError("Embedding dimension mismatch")
            return vectors
        except (ValueError, KeyError, TypeError) as error:
            raise RetryableJobError("Invalid Voyage embedding response") from error
