"""Provider-agnostic LLM client interfaces and protocols."""

from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMClient(Protocol):
    """Protocol defining standard LLM chat, structured output, and embeddings interface."""

    async def create_chat_completion(
        self,
        prompt: str,
        model: str | None = None,
        temperature: float = 0.0,
    ) -> str:
        """Create a chat completion response from a prompt.

        Args:
            prompt: Text prompt to send to the completion endpoint.
            model: Optional model name override.
            temperature: Sampling temperature. Defaults to 0.0.

        Returns:
            The raw text content response.
        """
        ...

    async def create_structured_completion(
        self,
        messages: list[dict[str, Any]],
        response_model: type[T],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> T:
        """Create a structured completion validated against a Pydantic model.

        Args:
            messages: List of chat messages (role and content).
            response_model: Pydantic model class to validate output against.
            model: Optional model name override.
            temperature: Sampling temperature. Defaults to 0.0.

        Returns:
            Instance of the validated Pydantic model.
        """
        ...

    async def create_embeddings(
        self,
        texts: list[str],
        model: str | None = None,
    ) -> list[list[float]]:
        """Create vector embeddings for a list of texts.

        Args:
            texts: List of text strings to embed.
            model: Optional model name override.

        Returns:
            List of embedding vectors.
        """
        ...
