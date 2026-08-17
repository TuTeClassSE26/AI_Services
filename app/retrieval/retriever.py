"""Semantic document retrieval boundary."""

from app.schemas.documents import VectorSearchResult
from app.services.embedding_service import EmbeddingService
from app.services.vector_service import VectorService


class DocumentRetriever:
    """Coordinate query embedding and Qdrant-backed vector search later."""

    def __init__(
        self,
        embedding_service: EmbeddingService,
        vector_service: VectorService,
    ) -> None:
        self._embedding_service = embedding_service
        self._vector_service = vector_service

    async def retrieve(
        self,
        query: str,
        limit: int = 5,
    ) -> list[VectorSearchResult]:
        """Retrieve semantic matches in a future RAG milestone."""
        del query, limit
        raise NotImplementedError("Document retrieval is not implemented")
