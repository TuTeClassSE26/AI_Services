"""Application-facing embedding service."""

from app.clients.openai_client import OpenAIClient


class EmbeddingService:
    """Create embeddings without exposing provider details to pipelines."""

    def __init__(self, client: OpenAIClient) -> None:
        self._client = client

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed text in a future implementation milestone."""
        del texts
        raise NotImplementedError("Embedding service is not implemented")
