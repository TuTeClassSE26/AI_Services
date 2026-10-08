"""Thin Qdrant vector database client skeleton."""

from app.core.config import Settings
from app.schemas.documents import DocumentChunk, VectorSearchResult


class QdrantClient:
    """Hold Qdrant settings; vector operations are intentionally absent."""

    def __init__(self, settings: Settings) -> None:
        self._url = settings.qdrant_url
        self._api_key = settings.qdrant_api_key
        self._collection = settings.qdrant_collection_documents

    async def upsert(self, chunks: list[DocumentChunk]) -> None:
        """Persist document vectors; currently raises NotImplementedError."""
        del chunks
        raise NotImplementedError("Qdrant upsert integration is not implemented")

    async def search(
        self, embedding: list[float], limit: int
    ) -> list[VectorSearchResult]:
        """Retrieve nearest document vectors; currently raises NotImplementedError."""
        del embedding, limit
        raise NotImplementedError("Qdrant search integration is not implemented")
