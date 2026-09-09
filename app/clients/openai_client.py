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
        selected_model = model or self._chat_model
        try:
            response = await client.chat.completions.create(
                **_completion_kwargs(
                    model=selected_model,
                    temperature=temperature,
                    messages=[{"role": "user", "content": prompt}],
                )
            )
        except Exception as error:
            raise _map_openai_error(
                error,
                operation="chat_completion",
                model=selected_model,
            ) from error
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
        selected_model = model or self._chat_model
        try:
            response = await client.beta.chat.completions.parse(
                **_completion_kwargs(
                    model=selected_model,
                    temperature=temperature,
                    messages=messages,
                    response_format=response_model,
                )
            )
        except ValidationError as error:
            raise JobValidationError(
                "OpenAI structured output failed schema validation."
            ) from error
        except Exception as error:
            raise _map_openai_error(
                error,
                operation="structured_completion",
                model=selected_model,
            ) from error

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
            raise _map_openai_error(
                error,
                operation="embeddings",
                model=model or self._embedding_model,
            ) from error
        return [item.embedding for item in response.data]

    def _require_client(self) -> AsyncOpenAI:
        if self._client is None or not self._api_key:
            raise PermanentJobError("OpenAI API key is not configured.")
        return self._client


_MAX_ERROR_DETAIL_CHARS = 400
_RETRYABLE_STATUS_CODES = frozenset({408, 409, 429, 500, 502, 503, 504})
_PERMANENT_STATUS_CODES = frozenset({400, 401, 403, 404, 413, 415, 422})


def _completion_kwargs(
    *,
    model: str,
    temperature: float,
    **kwargs: Any,
) -> dict[str, Any]:
    """Build Chat Completions kwargs, omitting temperature when the model rejects it."""
    params: dict[str, Any] = {"model": model, **kwargs}
    if _model_accepts_temperature(model):
        params["temperature"] = temperature
    return params


def _model_accepts_temperature(model: str) -> bool:
    name = model.strip().lower()
    if name.startswith(("o1", "o3", "o4")):
        return False
    # GPT-5.1 allows temperature; earlier GPT-5 snapshots often only accept the default.
    if name.startswith("gpt-5") and not name.startswith("gpt-5.1"):
        return False
    return True


def _map_openai_error(
    error: Exception,
    *,
    operation: str,
    model: str | None = None,
) -> Exception:
    """Map an OpenAI SDK error to a job error, keeping a short provider message."""
    _log_openai_error(error, operation=operation, model=model)
    summary = _openai_error_summary(error)
    if model:
        summary = f"model={model} {summary}"
    if isinstance(error, AuthenticationError | BadRequestError):
        return PermanentJobError(f"OpenAI rejected the request ({summary})")
    if isinstance(
        error,
        RateLimitError | APITimeoutError | APIConnectionError,
    ):
        return RetryableJobError(f"OpenAI request failed transiently ({summary})")
    if isinstance(error, APIStatusError):
        status = getattr(error, "status_code", None)
        if status in _RETRYABLE_STATUS_CODES:
            return RetryableJobError(f"OpenAI request failed transiently ({summary})")
        if status in _PERMANENT_STATUS_CODES:
            return PermanentJobError(f"OpenAI rejected the request ({summary})")
    logger.warning(
        "OpenAI unhandled error_type=%s operation=%s",
        type(error).__name__,
        operation,
    )
    return ExternalServiceError(f"OpenAI request failed ({summary})")


def _log_openai_error(
    error: Exception,
    *,
    operation: str,
    model: str | None = None,
) -> None:
    """Log provider status/code/message without request payloads or credentials."""
    logger.error(
        "OpenAI request failed operation=%s model=%s error_type=%s "
        "status=%s code=%s message=%s",
        operation,
        model,
        type(error).__name__,
        getattr(error, "status_code", None),
        _openai_error_code(error),
        _openai_error_message(error),
        exc_info=True,
    )


def _openai_error_summary(error: Exception) -> str:
    parts = [type(error).__name__]
    status = getattr(error, "status_code", None)
    if status is not None:
        parts.append(f"status={status}")
    code = _openai_error_code(error)
    if code:
        parts.append(f"code={code}")
    message = _openai_error_message(error)
    if message:
        parts.append(message)
    return " ".join(parts)


def _openai_error_code(error: Exception) -> str | None:
    body = getattr(error, "body", None)
    if isinstance(body, dict):
        nested = body.get("error")
        if isinstance(nested, dict):
            code = nested.get("code")
            if code:
                return str(code)
        code = body.get("code")
        if code:
            return str(code)
    code = getattr(error, "code", None)
    return str(code) if code else None


def _openai_error_message(error: Exception) -> str:
    body = getattr(error, "body", None)
    message: str | None = None
    if isinstance(body, dict):
        nested = body.get("error")
        if isinstance(nested, dict) and nested.get("message"):
            message = str(nested["message"])
        elif body.get("message"):
            message = str(body["message"])
    if not message:
        message = str(error)
    compact = " ".join(message.split())
    if len(compact) <= _MAX_ERROR_DETAIL_CHARS:
        return compact
    return compact[: _MAX_ERROR_DETAIL_CHARS - 3] + "..."
