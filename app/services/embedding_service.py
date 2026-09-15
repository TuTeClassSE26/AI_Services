"""Application-facing embedding service using Voyage AI and fallback providers."""

import logging
from typing import List, Optional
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
        client: Optional[VoyageClient] = None,
        settings: Optional[Settings] = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.client = client or VoyageClient(self.settings)
        self.batch_size = self.settings.embedding_batch_size or 32

    async def embed_texts(
        self,
        texts: List[str],
        input_type: str = "document",
    ) -> List[List[float]]:
        """
        Embed danh sách chuỗi văn bản theo batch.
        
        Args:
            texts: Danh sách chuỗi cần embed.
            input_type: 'document' cho knowledge ingestion, 'query' cho search.
        """
        if not texts:
            return []

        all_embeddings: List[List[float]] = []

        for i in range(0, len(texts), self.batch_size):
            batch = texts[i : i + self.batch_size]
            logger.info(f"Embedding batch {i // self.batch_size + 1} ({len(batch)} items) using {self.settings.embedding_model}...")
            
            embeddings = await self.client.create_embeddings(
                texts=batch,
                input_type=input_type,
            )
            all_embeddings.extend(embeddings)

        return all_embeddings

    async def embed_query(self, query: str) -> List[float]:
        """Embed một câu truy vấn đơn lẻ để tìm kiếm (input_type='query')."""
        results = await self.embed_texts([query], input_type="query")
        return results[0] if results else []
