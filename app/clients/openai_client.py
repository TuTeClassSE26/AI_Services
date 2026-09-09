"""Thin OpenAI API client with timeout and job-error mapping."""

from __future__ import annotations

import logging
from typing import Any, TypeVar

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    AuthenticationError,
    BadRequestError,
    RateLimitError,
)
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.exceptions import (
    ExternalServiceError,
    JobValidationError,
    PermanentJobError,
    RetryableJobError,
)

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class OpenAIClient:
    """Call OpenAI Chat Completions and map failures to job errors.

    Implements ``app.clients.base_llm.LLMClient``. SDK response objects never
    leave this module.
    """

    def __init__(self, settings: Settings) -> None:
        self._api_key = settings.openai_api_key
        self._chat_model = settings.openai_chat_model or "gpt-4o-mini"
        self._embedding_model = (
            settings.openai_embedding_model or "text-embedding-3-small"
        )
        self._timeout_seconds = settings.openai_timeout_seconds
        self._client: AsyncOpenAI | None = None
        if self._api_key:
            self._client = AsyncOpenAI(
                api_key=self._api_key,
                timeout=self._timeout_seconds,
            )

    async def create_chat_completion(
        self,
        prompt: str,
        model: str | None = None,
        temperature: float = 0.0,
    ) -> str:
        """Create a chat completion response.

        Args:
            prompt: Text prompt to send to the chat completion endpoint.
            model: Optional model name override.
            temperature: Sampling temperature. Defaults to 0.0.

        Returns:
            The raw text content response.

        Raises:
            PermanentJobError: If the API key is missing or invalid.
            RetryableJobError: If a transient rate limit or timeout occurs.
            ExternalServiceError: If OpenAI service returns an unhandled error.
        """
        client = self._require_client()
        try:
            response = await client.chat.completions.create(
                model=model or self._chat_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=temperature,
            )
        except Exception as error:
            raise _map_openai_error(error) from error
        content = response.choices[0].message.content if response.choices else None
        return content or ""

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
            response_model: Pydantic model class to validate the structured output against.
            model: Optional model name override.
            temperature: Sampling temperature. Defaults to 0.0.

        Returns:
            Instance of the validated Pydantic model.

        Raises:
            PermanentJobError: If the API key is missing or configuration is invalid.
            RetryableJobError: If a timeout, rate limit, or transient connection issue occurs.
            JobValidationError: If the model output fails schema validation.
            ExternalServiceError: If an unexpected error occurs during completion.
        """
        client = self._require_client()
        try:
            response = await client.beta.chat.completions.parse(
                model=model or self._chat_model,
                messages=messages,  # type: ignore[arg-type]
                response_format=response_model,
                temperature=temperature,
            )
        except ValidationError as error:
            raise JobValidationError(
                "OpenAI structured output failed schema validation."
            ) from error
        except Exception as error:
            raise _map_openai_error(error) from error

        parsed = response.choices[0].message.parsed if response.choices else None
        if parsed is None:
            raise JobValidationError("OpenAI structured output was empty.")
        return parsed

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

        Raises:
            PermanentJobError: If API key is missing.
            RetryableJobError: If a transient error occurs.
        """
        client = self._require_client()
        try:
            response = await client.embeddings.create(
                model=model or self._embedding_model,
                input=texts,
            )
        except Exception as error:
            raise _map_openai_error(error) from error
        return [item.embedding for item in response.data]

    def _require_client(self) -> AsyncOpenAI:
        if self._client is None or not self._api_key:
            raise PermanentJobError("OpenAI API key is not configured.")
        return self._client


def _map_openai_error(error: Exception) -> Exception:
    if isinstance(error, AuthenticationError | BadRequestError):
        return PermanentJobError("OpenAI rejected the request.")
    if isinstance(
        error,
        RateLimitError | APITimeoutError | APIConnectionError,
    ):
        return RetryableJobError("OpenAI request failed transiently.")
    if isinstance(error, APIStatusError):
        status = getattr(error, "status_code", None)
        if status in {408, 409, 429, 500, 502, 503, 504}:
            return RetryableJobError("OpenAI request failed transiently.")
        if status in {400, 401, 403, 404, 422}:
            return PermanentJobError("OpenAI rejected the request.")
    logger.warning("OpenAI unhandled error_type=%s", type(error).__name__)
    return ExternalServiceError("OpenAI request failed.")
