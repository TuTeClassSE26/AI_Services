"""Thin Azure AI Document Intelligence client skeleton."""

from app.core.config import Settings
from app.schemas.documents import ParsedDocument


class AzureDocumentClient:
    """Hold Azure settings; document analysis calls are intentionally absent."""

    def __init__(self, settings: Settings) -> None:
        self._endpoint = settings.azure_document_intelligence_endpoint
        self._api_key = settings.azure_document_intelligence_api_key

    async def analyze(self, content: bytes) -> ParsedDocument:
        del content
        raise NotImplementedError("Azure document integration is not implemented")
