"""Convert extracted document output into the internal RAG representation."""

from collections.abc import Mapping
from uuid import UUID

from app.schemas.documents import LoadedDocument, ParsedDocument


class DocumentLoader:
    """Map parsed Azure output to a provider-independent document model."""

    def load(
        self,
        document_id: UUID,
        parsed_document: ParsedDocument,
        metadata: Mapping[str, str] | None = None,
    ) -> LoadedDocument:
        """Convert parsed content in a future document-processing milestone."""
        del document_id, parsed_document, metadata
        raise NotImplementedError("Document loader is not implemented")
