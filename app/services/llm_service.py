"""Application-facing LLM service."""

from app.clients.openai_client import OpenAIClient


class LLMService:
    """Expose LLM capabilities without coupling callers to OpenAI."""

    def __init__(self, client: OpenAIClient) -> None:
        self._client = client

    async def generate_text(self, prompt: str) -> str:
        """Generate text in a future implementation milestone."""
        del prompt
        raise NotImplementedError("LLM service is not implemented")
