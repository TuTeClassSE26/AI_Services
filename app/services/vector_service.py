"""Application-facing vector retrieval service."""

from app.clients.qdrant_client import QdrantClient
from app.schemas.documents import DocumentChunk, VectorSearchResult


class VectorService:
    """Index and retrieve document vectors without owning business data."""

    def __init__(self, client: QdrantClient) -> None:
        self._client = client

    async def index_chunks(self, chunks: list[DocumentChunk]) -> None:
        """Index chunks in a future implementation milestone."""
        del chunks
        raise NotImplementedError("Vector service is not implemented")

    async def search(
        self, embedding: list[float], limit: int = 5
    ) -> list[VectorSearchResult]:
        """Search document context in a future implementation milestone."""
        del embedding, limit
        raise NotImplementedError("Vector service is not implemented")
