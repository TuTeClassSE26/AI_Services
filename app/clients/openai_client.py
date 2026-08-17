"""Thin OpenAI API client skeleton."""

from app.core.config import Settings


class OpenAIClient:
    """Hold OpenAI connection settings; API calls are intentionally absent."""

    def __init__(self, settings: Settings) -> None:
        self._api_key = settings.openai_api_key
        self._chat_model = settings.openai_chat_model
        self._embedding_model = settings.openai_embedding_model

    async def create_chat_completion(self, prompt: str) -> str:
        del prompt
        raise NotImplementedError("OpenAI chat integration is not implemented")

    async def create_embeddings(self, texts: list[str]) -> list[list[float]]:
        del texts
        raise NotImplementedError("OpenAI embedding integration is not implemented")
