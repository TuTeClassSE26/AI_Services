"""Real Embedding Clients for Voyage AI and OpenAI.

Implements EmbeddingClientProtocol with:
- Chunked batching (e.g. 64 or 128 items per request)
- Semaphore-based concurrency limiting
- Exponential backoff with random full jitter
- Strict vector dimension verification
"""

import asyncio
import logging
import random
from typing import Any

import httpx

from app.core import ai_log
from app.core.config import Settings

logger = logging.getLogger(__name__)


class VoyageEmbeddingClient:
    """Async embedding client for Voyage AI API with batching, concurrency and jitter backoff."""

    def __init__(
        self,
        api_key: str,
        model: str = "voyage-4",
        dimension: int = 1024,
        batch_size: int = 64,
        max_concurrency: int = 4,
        timeout_seconds: float = 30.0,
        max_retries: int = 3,
        base_url: str = "https://api.voyageai.com/v1/embeddings",
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._dimension = dimension
        self._batch_size = max(1, batch_size)
        self._semaphore = asyncio.Semaphore(max(1, max_concurrency))
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._base_url = base_url

    async def embed_single(self, text: str) -> list[float]:
        """Embed a single text string."""
        results = await self.embed_many([text])
        return results[0]

    async def _send_batch(
        self, client: httpx.AsyncClient, batch: list[str]
    ) -> list[list[float]]:
        """Send a single batch under concurrency semaphore with jitter retry."""
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "input": batch,
            "model": self._model,
        }

        async with self._semaphore:
            for attempt in range(1, self._max_retries + 1):
                try:
                    response = await client.post(
                        self._base_url,
                        headers=headers,
                        json=payload,
                    )
                    if response.status_code == 200:
                        data = response.json()
                        raw_data = data.get("data", [])
                        embeddings = [item["embedding"] for item in raw_data]
                        if len(embeddings) != len(batch):
                            raise ValueError(
                                f"Voyage API returned {len(embeddings)} vectors for {len(batch)} inputs."
                            )
                        for idx, vec in enumerate(embeddings):
                            if len(vec) != self._dimension:
                                raise ValueError(
                                    f"Voyage API vector at index {idx} has length {len(vec)}, expected declared dimension {self._dimension}."
                                )
                        return embeddings

                    if (
                        response.status_code in (429, 500, 502, 503, 504)
                        and attempt < self._max_retries
                    ):
                        base_backoff = 2**attempt * 0.5
                        jitter = random.uniform(0.1, 0.5)
                        backoff = base_backoff + jitter
                        logger.warning(
                            "Voyage API returned HTTP %s (attempt %s/%s). Retrying in %.2fs with jitter...",
                            response.status_code,
                            attempt,
                            self._max_retries,
                            backoff,
                        )
                        await asyncio.sleep(backoff)
                        continue

                    response.raise_for_status()

                except (httpx.RequestError, httpx.HTTPStatusError) as exc:
                    if attempt < self._max_retries:
                        base_backoff = 2**attempt * 0.5
                        jitter = random.uniform(0.1, 0.5)
                        backoff = base_backoff + jitter
                        logger.warning(
                            "Voyage API request error (%s) (attempt %s/%s). Retrying in %.2fs with jitter...",
                            exc,
                            attempt,
                            self._max_retries,
                            backoff,
                        )
                        await asyncio.sleep(backoff)
                    else:
                        logger.error(
                            "Voyage API call failed after %s attempts: %s",
                            self._max_retries,
                            exc,
                        )
                        raise

        raise RuntimeError("Failed to generate embeddings from Voyage API.")

    async def embed_many(self, texts: list[str]) -> list[list[float]]:
        """Embed a list of text strings by chunking into smaller batches."""
        if not texts:
            return []
        with ai_log.capture(
            provider="voyage",
            operation="embeddings",
            model=self._model,
            request=ai_log.embedding_request(texts),
        ) as call:
            vectors = await self._embed_batches(texts)
            if call:
                call.set_output(ai_log.vector_summary(vectors))
            return vectors

    async def _embed_batches(self, texts: list[str]) -> list[list[float]]:
        batches = [
            texts[i : i + self._batch_size]
            for i in range(0, len(texts), self._batch_size)
        ]
        all_embeddings: list[list[float]] = []

        async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
            tasks = [self._send_batch(client, batch) for batch in batches]
            results = await asyncio.gather(*tasks)
            for batch_res in results:
                all_embeddings.extend(batch_res)

        return all_embeddings


class OpenAIEmbeddingClient:
    """Async embedding client for OpenAI API with batching, concurrency and jitter backoff."""

    def __init__(
        self,
        api_key: str,
        model: str = "text-embedding-3-large",
        dimension: int = 1024,
        batch_size: int = 128,
        max_concurrency: int = 4,
        timeout_seconds: float = 30.0,
        max_retries: int = 3,
        base_url: str = "https://api.openai.com/v1/embeddings",
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._dimension = dimension
        self._batch_size = max(1, batch_size)
        self._semaphore = asyncio.Semaphore(max(1, max_concurrency))
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._base_url = base_url

    async def embed_single(self, text: str) -> list[float]:
        """Embed a single text string."""
        results = await self.embed_many([text])
        return results[0]

    async def _send_batch(
        self, client: httpx.AsyncClient, batch: list[str]
    ) -> list[list[float]]:
        """Send a single batch under concurrency semaphore with jitter retry."""
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "input": batch,
            "model": self._model,
            "dimensions": self._dimension,
        }

        async with self._semaphore:
            for attempt in range(1, self._max_retries + 1):
                try:
                    response = await client.post(
                        self._base_url,
                        headers=headers,
                        json=payload,
                    )
                    if response.status_code == 200:
                        data = response.json()
                        raw_data = data.get("data", [])
                        embeddings = [item["embedding"] for item in raw_data]
                        if len(embeddings) != len(batch):
                            raise ValueError(
                                f"OpenAI API returned {len(embeddings)} vectors for {len(batch)} inputs."
                            )
                        for idx, vec in enumerate(embeddings):
                            if len(vec) != self._dimension:
                                raise ValueError(
                                    f"OpenAI API vector at index {idx} has length {len(vec)}, expected declared dimension {self._dimension}."
                                )
                        return embeddings

                    if (
                        response.status_code in (429, 500, 502, 503, 504)
                        and attempt < self._max_retries
                    ):
                        base_backoff = 2**attempt * 0.5
                        jitter = random.uniform(0.1, 0.5)
                        backoff = base_backoff + jitter
                        logger.warning(
                            "OpenAI API returned HTTP %s (attempt %s/%s). Retrying in %.2fs with jitter...",
                            response.status_code,
                            attempt,
                            self._max_retries,
                            backoff,
                        )
                        await asyncio.sleep(backoff)
                        continue

                    response.raise_for_status()

                except (httpx.RequestError, httpx.HTTPStatusError) as exc:
                    if attempt < self._max_retries:
                        base_backoff = 2**attempt * 0.5
                        jitter = random.uniform(0.1, 0.5)
                        backoff = base_backoff + jitter
                        logger.warning(
                            "OpenAI API request error (%s) (attempt %s/%s). Retrying in %.2fs with jitter...",
                            exc,
                            attempt,
                            self._max_retries,
                            backoff,
                        )
                        await asyncio.sleep(backoff)
                    else:
                        logger.error(
                            "OpenAI API call failed after %s attempts: %s",
                            self._max_retries,
                            exc,
                        )
                        raise

        raise RuntimeError("Failed to generate embeddings from OpenAI API.")

    async def embed_many(self, texts: list[str]) -> list[list[float]]:
        """Embed a list of text strings by chunking into smaller batches."""
        if not texts:
            return []
        with ai_log.capture(
            provider="openai",
            operation="embeddings",
            model=self._model,
            request=ai_log.embedding_request(texts),
        ) as call:
            vectors = await self._embed_batches(texts)
            if call:
                call.set_output(ai_log.vector_summary(vectors))
            return vectors

    async def _embed_batches(self, texts: list[str]) -> list[list[float]]:
        batches = [
            texts[i : i + self._batch_size]
            for i in range(0, len(texts), self._batch_size)
        ]
        all_embeddings: list[list[float]] = []

        async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
            tasks = [self._send_batch(client, batch) for batch in batches]
            results = await asyncio.gather(*tasks)
            for batch_res in results:
                all_embeddings.extend(batch_res)

        return all_embeddings


def create_embedding_client(
    settings: Settings,
) -> VoyageEmbeddingClient | OpenAIEmbeddingClient | None:
    """Factory creating the appropriate real embedding client based on environment settings."""
    if settings.voyage_api_key and "voyage" in settings.embedding_model.lower():
        return VoyageEmbeddingClient(
            api_key=settings.voyage_api_key,
            model=settings.embedding_model,
            dimension=settings.embedding_dimension,
            batch_size=getattr(settings, "embedding_batch_size", 32),
            max_concurrency=getattr(settings, "embedding_max_concurrency", 2),
        )

    if settings.openai_api_key and (
        "openai" in settings.embedding_model.lower()
        or "text-embedding" in settings.embedding_model.lower()
    ):
        return OpenAIEmbeddingClient(
            api_key=settings.openai_api_key,
            model=settings.embedding_model,
            dimension=settings.embedding_dimension,
            batch_size=getattr(settings, "embedding_batch_size", 32),
            max_concurrency=getattr(settings, "embedding_max_concurrency", 2),
        )

    return None
