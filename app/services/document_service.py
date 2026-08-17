"""Application-facing document parsing service."""

from app.clients.azure_document_client import AzureDocumentClient
from app.schemas.documents import ParsedDocument


class DocumentService:
    """Parse and normalize documents through Azure Document Intelligence."""

    def __init__(self, client: AzureDocumentClient) -> None:
        self._client = client

    async def parse(self, content: bytes) -> ParsedDocument:
        """Parse document bytes in a future implementation milestone."""
        del content
        raise NotImplementedError("Document service is not implemented")
