"""Application-facing embedding service using Voyage AI and fallback providers."""

import asyncio
import logging

from app.clients.voyage_client import VoyageClient
from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


class EmbeddingService:
    """
    Embedding Service chịu trách nhiệm:
    1. Quản lý kết nối tới Voyage AI client.
    2. Batching các yêu cầu embedding theo `embedding_batch_size`.
    3. Hỗ trợ 2 chế độ `document` (khi index) và `query` (khi search).
    """

    def __init__(
        self,
        client: VoyageClient,
        settings: Settings | None = None,
        batch_size: int | None = None,
        inter_batch_delay: float | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.client = client
        # Tier trả phí: dùng embedding_batch_size (mặc định 32), chỉnh qua EMBEDDING_BATCH_SIZE
        self.batch_size = batch_size or self.settings.embedding_batch_size
        self.inter_batch_delay = (
            inter_batch_delay
            if inter_batch_delay is not None
            else self.settings.embedding_inter_batch_delay_seconds
        )

    async def embed_texts(
        self,
        texts: list[str],
        input_type: str = "document",
    ) -> list[list[float]]:
        """
        Embed danh sách chuỗi văn bản theo batch.

        Args:
            texts: Danh sách chuỗi cần embed.
            input_type: 'document' cho knowledge ingestion, 'query' cho search.
        """
        if not texts:
            return []

        all_embeddings: list[list[float]] = []
        total_batches = (len(texts) + self.batch_size - 1) // self.batch_size

        for idx, i in enumerate(range(0, len(texts), self.batch_size), 1):
            batch = texts[i : i + self.batch_size]
            logger.info(
                "Embedding batch %d/%d (%d items) using %s...",
                idx,
                total_batches,
                len(batch),
                self.settings.embedding_model,
            )

            embeddings = await self.client.create_embeddings(
                texts=batch,
                input_type=input_type,
            )
            all_embeddings.extend(embeddings)

            # Delay nhẹ giữa các batch khi có nhiều batch để tránh vượt TPM/RPM
            if idx < total_batches and self.inter_batch_delay > 0:
                await asyncio.sleep(self.inter_batch_delay)

        return all_embeddings

    async def embed_query(self, query: str) -> list[float]:
        """Embed một câu truy vấn đơn lẻ để tìm kiếm (input_type='query')."""
        results = await self.embed_texts([query], input_type="query")
        return results[0] if results else []
