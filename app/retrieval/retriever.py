"""Semantic document retrieval boundary."""

from app.schemas.documents import VectorSearchResult
from app.services.embedding_service import EmbeddingService


class DocumentRetriever:
    """Teacher-document retrieval, not implemented yet. Knowledge RAG lives in pgvector (essay_grading retrieval)."""

    def __init__(self, embedding_service: EmbeddingService) -> None:
        self._embedding_service = embedding_service

    async def retrieve(
        self,
        query: str,
        limit: int = 5,
    ) -> list[VectorSearchResult]:
        """Retrieve semantic matches in a future RAG milestone."""
        del query, limit
        raise NotImplementedError("Document retrieval is not implemented")
