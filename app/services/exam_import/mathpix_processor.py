"""Cache one Mathpix process-document call per source for preview + extract."""

from __future__ import annotations

import asyncio
import hashlib
import logging

from app.clients.mathpix_client import MathpixClient, MathpixDocumentResult
from app.services.exam_import_stages import SourceDocument

logger = logging.getLogger(__name__)


class MathpixDocumentProcessor:
    """Submit a source document to Mathpix once and reuse the mapped result.

    Preview generation (office files) and layout extraction share this cache so
    a job does not pay for two ``/v3/pdf`` submissions.
    """

    def __init__(self, client: MathpixClient) -> None:
        self._client = client
        self._lock = asyncio.Lock()
        self._cache_key: str | None = None
        self._result: MathpixDocumentResult | None = None

    @property
    def result(self) -> MathpixDocumentResult | None:
        """Return the cached Mathpix result, if a document has been processed."""
        return self._result

    async def process(self, source: SourceDocument) -> MathpixDocumentResult:
        """Process ``source`` or return the cached result for the same bytes."""
        cache_key = hashlib.sha256(source.content).hexdigest()
        async with self._lock:
            if self._result is not None and self._cache_key == cache_key:
                return self._result
            result = await self._client.process_document(
                source.content,
                source.file_name,
            )
            self._cache_key = cache_key
            self._result = result
            return result
