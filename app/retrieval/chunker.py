"""Document chunking boundary for RAG ingestion."""

from app.schemas.documents import DocumentChunk, LoadedDocument


class DocumentChunker:
    """Split an internal document into retrievable chunks later."""

    def chunk(self, document: LoadedDocument) -> list[DocumentChunk]:
        """Apply a production chunking strategy in a future milestone."""
        del document
        raise NotImplementedError("Document chunking is not implemented")
