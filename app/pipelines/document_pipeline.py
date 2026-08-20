"""Document ingestion pipeline skeleton."""

from app.retrieval.chunker import DocumentChunker
from app.retrieval.document_loader import DocumentLoader
from app.schemas.documents import DocumentProcessJob
from app.services.document_service import DocumentService
from app.services.embedding_service import EmbeddingService
from app.services.storage_service import StorageService
from app.services.vector_service import VectorService


class DocumentPipeline:
    """Coordinate S3 retrieval, parsing, chunking, embedding, and indexing."""

    def __init__(
        self,
        storage_service: StorageService,
        document_service: DocumentService,
        document_loader: DocumentLoader,
        chunker: DocumentChunker,
        embedding_service: EmbeddingService,
        vector_service: VectorService,
    ) -> None:
        self._storage_service = storage_service
        self._document_service = document_service
        self._document_loader = document_loader
        self._chunker = chunker
        self._embedding_service = embedding_service
        self._vector_service = vector_service

    async def run(self, job: DocumentProcessJob) -> None:
        """Process a document in a future implementation milestone."""
        del job
        raise NotImplementedError("Document pipeline is not implemented")
