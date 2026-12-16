"""Thin OpenAI API client with timeout and job-error mapping."""

from __future__ import annotations

import inspect
import json
import logging
from base64 import b64encode
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, TypeVar

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    AuthenticationError,
    BadRequestError,
    LengthFinishReasonError,
    RateLimitError,
)
from pydantic import BaseModel, ValidationError

from app.core import ai_log, usage_meter
from app.core.config import Settings
from app.core.exceptions import (
    ExternalServiceError,
    JobValidationError,
    PermanentJobError,
    RetryableJobError,
)
from app.core.latex_escapes import restore_latex_in_model

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# USD per 1M tokens: (uncached input, cached input, output).
_MODEL_USD_PER_MILLION: tuple[tuple[str, tuple[float, float, float]], ...] = (
    ("gpt-5.4-mini", (0.75, 0.075, 4.50)),
    ("gpt-5.4-nano", (0.20, 0.02, 1.25)),
    ("gpt-5.4", (2.50, 0.25, 15.00)),
    ("gpt-5-mini", (0.25, 0.025, 2.00)),
    ("gpt-4o-mini", (0.15, 0.075, 0.60)),
    ("gpt-4o", (2.50, 1.25, 10.00)),
    ("text-embedding-3-small", (0.02, 0.02, 0.0)),
    ("text-embedding-3-large", (0.13, 0.13, 0.0)),
)


@dataclass(frozen=True, slots=True)
class TokenUsage:
    """Token counts from one OpenAI Chat Completions response."""

    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    reasoning_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        """Return the combined prompt and completion token count."""
        return self.input_tokens + self.output_tokens

    def __add__(self, other: TokenUsage) -> TokenUsage:
        if not isinstance(other, TokenUsage):
            return NotImplemented
        return TokenUsage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cached_tokens=self.cached_tokens + other.cached_tokens,
            reasoning_tokens=self.reasoning_tokens + other.reasoning_tokens,
        )


def usage_from_response(response: Any) -> TokenUsage:
    """Read prompt/completion/cached counts from an SDK response object."""
    usage = getattr(response, "usage", None)
    if usage is None:
        return TokenUsage()
    input_tokens = int(
        getattr(usage, "prompt_tokens", None)
        or getattr(usage, "input_tokens", None)
        or 0
    )
    output_tokens = int(
        getattr(usage, "completion_tokens", None)
        or getattr(usage, "output_tokens", None)
        or 0
    )
    prompt_details = getattr(usage, "prompt_tokens_details", None)
    cached_tokens = int(getattr(prompt_details, "cached_tokens", 0) or 0)
    completion_details = getattr(usage, "completion_tokens_details", None)
    reasoning_tokens = int(getattr(completion_details, "reasoning_tokens", 0) or 0)
    return TokenUsage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_tokens=cached_tokens,
        reasoning_tokens=reasoning_tokens,
    )


def estimate_cost_usd(model: str | None, usage: TokenUsage) -> float | None:
    """Estimate USD cost from published per-million rates; None if model unknown."""
    rates = _price_for_model(model)
    if rates is None:
        return None
    input_rate, cached_rate, output_rate = rates
    uncached = max(0, usage.input_tokens - usage.cached_tokens)
    return (
        uncached * input_rate
        + usage.cached_tokens * cached_rate
        + usage.output_tokens * output_rate
    ) / 1_000_000


def _price_for_model(model: str | None) -> tuple[float, float, float] | None:
    if not model:
        return None
    name = model.strip().lower()
    for prefix, rates in _MODEL_USD_PER_MILLION:
        if name == prefix or name.startswith(f"{prefix}-"):
            return rates
    return None


def meter_usage(model: str | None, usage: TokenUsage) -> None:
    """Add one response to the active billing meter (see ``app.core.usage_meter``)."""
    usage_meter.record_usage(
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cached_tokens=usage.cached_tokens,
        cost_usd=estimate_cost_usd(model, usage),
    )


def log_token_usage(
    *,
    operation: str,
    model: str | None,
    usage: TokenUsage,
    request_index: int | None = None,
) -> None:
    """Log billed tokens and an estimated USD cost for one or many requests."""
    cost = estimate_cost_usd(model, usage)
    cost_text = f"{cost:.6f}" if cost is not None else "unknown"
    prefix = f"request_index={request_index} " if request_index is not None else ""
    logger.info(
        "OpenAI usage %soperation=%s model=%s input_tokens=%s output_tokens=%s "
        "cached_tokens=%s reasoning_tokens=%s total_tokens=%s estimated_cost_usd=%s",
        prefix,
        operation,
        model,
        usage.input_tokens,
        usage.output_tokens,
        usage.cached_tokens,
        usage.reasoning_tokens,
        usage.total_tokens,
        cost_text,
    )


def build_multimodal_user_content(
    text: str,
    images: Sequence[tuple[str, bytes]] = (),
) -> list[dict[str, Any]]:
    """Build Chat Completions user ``content`` with text plus vision data URLs.

    Each image is ``(mime_type, bytes)``. Missing or empty bytes are skipped.
    """
    parts: list[dict[str, Any]] = [{"type": "text", "text": text}]
    for mime_type, payload in images:
        if not payload:
            continue
        media = mime_type.strip() or "image/png"
        encoded = b64encode(payload).decode("ascii")
        parts.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:{media};base64,{encoded}"},
            }
        )
    return parts


class OpenAIClient:
    """Call OpenAI Chat Completions and map failures to job errors.

    Implements ``app.clients.base_llm.LLMClient``. SDK response objects never
    leave this module.
    """

    def __init__(self, settings: Settings) -> None:
        self._api_key = settings.openai_api_key
        self._chat_model = settings.openai_chat_model
        self._reasoning_effort_override = (
            settings.openai_reasoning_effort.strip()
            if settings.openai_reasoning_effort
            else None
        )
        self._embedding_model = (
            settings.openai_embedding_model or "text-embedding-3-small"
        )
        self._timeout_seconds = settings.openai_timeout_seconds
        self.last_usage = TokenUsage()
        self._client: AsyncOpenAI | None = None
        if self._api_key:
            self._client = AsyncOpenAI(
                api_key=self._api_key,
                timeout=self._timeout_seconds,
                max_retries=0,  # The job consumer owns transient retries.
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
        selected_model = model or self._chat_model
        with ai_log.capture(
            provider="openai",
            operation="chat_completion",
            model=selected_model,
            request={"messages": [{"role": "user", "content": prompt}]},
        ) as call:
            text = await self._chat_completion(prompt, selected_model, temperature)
            if call:
                call.set_output(text)
            return text

    async def _chat_completion(
        self, prompt: str, selected_model: str, temperature: float
    ) -> str:
        client = self._require_client()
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
        self._record_usage(response, operation="chat_completion", model=selected_model)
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
            messages: Chat messages. User ``content`` may be a string or a
                multimodal list of text and ``image_url`` parts.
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
        selected_model = model or self._chat_model
        with ai_log.capture(
            provider="openai",
            operation=response_model.__name__,
            model=selected_model,
            request={"messages": messages},
        ) as call:
            parsed = await self._structured_completion(
                messages, response_model, selected_model, temperature
            )
            if call:
                call.set_output(parsed)
            return parsed

    async def _structured_completion(
        self,
        messages: list[dict[str, Any]],
        response_model: type[T],
        selected_model: str,
        temperature: float,
    ) -> T:
        client = self._require_client()
        try:
            completion_kwargs = _completion_kwargs(
                model=selected_model,
                temperature=temperature,
                messages=messages,
                response_format=response_model,
                # A response model may ask for more reasoning than the default.
                reasoning_effort=_resolve_reasoning_effort(
                    selected_model,
                    override=getattr(response_model, "reasoning_effort", None)
                    or self._reasoning_effort_override,
                ),
            )
            output_budget = getattr(response_model, "completion_token_budget", None)
            if output_budget is not None:
                completion_kwargs["max_completion_tokens"] = output_budget
            for attempt in range(2):
                try:
                    response = await client.beta.chat.completions.parse(
                        **completion_kwargs
                    )
                    break
                except LengthFinishReasonError as error:
                    self._record_usage(
                        error.completion,
                        operation="structured_completion_truncated",
                        model=selected_model,
                    )
                    if attempt == 1:
                        raise JobValidationError(
                            "OpenAI structured output remained truncated after one correction."
                        ) from error
                    logger.warning(
                        "Structured output truncated; requesting one concise correction model=%s",
                        selected_model,
                    )
                    completion_kwargs["messages"] = [
                        *messages,
                        {
                            "role": "user",
                            "content": "The previous response exceeded the output limit. Return a complete concise JSON object matching the schema. Include every required decision exactly once. Keep each feedback to one short sentence and evidence to a brief excerpt. Do not repeat the problem or entire solution. Do not invent missing evidence or omit required decisions.",
                        },
                    ]
        except JobValidationError:
            raise
        except ValidationError as error:
            logger.warning(
                "OpenAI structured output schema errors: %s",
                [
                    (".".join(str(part) for part in item["loc"]), item["type"])
                    for item in error.errors(include_input=False, include_url=False)
                ][:10],
            )
            raise JobValidationError(
                "OpenAI structured output failed schema validation."
            ) from error
        except Exception as error:
            raise _map_openai_error(
                error,
                operation="structured_completion",
                model=selected_model,
            ) from error

        self._record_usage(
            response, operation="structured_completion", model=selected_model
        )
        parsed = response.choices[0].message.parsed if response.choices else None
        if parsed is None:
            raise JobValidationError("OpenAI structured output was empty.")
        return restore_latex_in_model(parsed)

    def _record_usage(self, response: Any, *, operation: str, model: str) -> None:
        self.last_usage = usage_from_response(response)
        log_token_usage(operation=operation, model=model, usage=self.last_usage)
        meter_usage(model, self.last_usage)
        call = ai_log.current_call()
        if call:
            call.add_usage(
                input_tokens=self.last_usage.input_tokens,
                output_tokens=self.last_usage.output_tokens,
                cached_tokens=self.last_usage.cached_tokens,
                reasoning_tokens=self.last_usage.reasoning_tokens,
                cost_usd=estimate_cost_usd(model, self.last_usage),
            )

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
        with ai_log.capture(
            provider="openai",
            operation="embeddings",
            model=model or self._embedding_model,
            request=ai_log.embedding_request(texts),
        ) as call:
            vectors = await self._embeddings(texts, model)
            if call:
                call.set_output(ai_log.vector_summary(vectors))
            return vectors

    async def _embeddings(
        self, texts: list[str], model: str | None
    ) -> list[list[float]]:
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
        self._record_usage(
            response, operation="embeddings", model=model or self._embedding_model
        )
        return [item.embedding for item in response.data]

    async def create_batch_job(
        self,
        requests: list[dict[str, Any]],
        model: str | None = None,
    ) -> str:
        """Upload a .jsonl file and launch an OpenAI Batch Job for 50% discount.

        Args:
            requests: List of dicts with keys: 'custom_id', 'messages', and optional 'response_model'
            model: Optional model override.

        Returns:
            The batch_id string (e.g. 'batch_abc123').
        """
        client = self._require_client()
        selected_model = model or self._chat_model

        with ai_log.capture(
            provider="openai",
            operation="create_batch_job",
            model=selected_model,
            request={"requests": requests and [r.get("messages") for r in requests]},
            owner=("essay_grading", "BATCH_RUBRIC"),
        ) as call:
            batch_id = await self._submit_batch(client, requests, selected_model)
            if call:
                call.set_output({"batchId": batch_id})
            return batch_id

    async def _submit_batch(
        self,
        client: AsyncOpenAI,
        requests: list[dict[str, Any]],
        selected_model: str,
    ) -> str:
        jsonl_lines: list[str] = []
        for req in requests:
            custom_id = str(req.get("custom_id") or "req_1")
            messages = req.get("messages", [])
            resp_model = req.get("response_model")

            body: dict[str, Any] = {
                "model": selected_model,
                "messages": messages,
            }
            if resp_model and hasattr(resp_model, "model_json_schema"):
                body["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": resp_model.__name__,
                        "schema": resp_model.model_json_schema(),
                        "strict": True,
                    },
                }

            line_obj = {
                "custom_id": custom_id,
                "method": "POST",
                "url": "/v1/chat/completions",
                "body": body,
            }
            jsonl_lines.append(json.dumps(line_obj, ensure_ascii=False))

        file_bytes = "\n".join(jsonl_lines).encode("utf-8")

        try:
            uploaded_file = await client.files.create(
                file=("batch_requests.jsonl", file_bytes, "application/jsonl"),
                purpose="batch",
            )
            logger.info(
                "Uploaded OpenAI Batch file_id=%s (%d requests)",
                uploaded_file.id,
                len(requests),
            )

            batch = await client.batches.create(
                input_file_id=uploaded_file.id,
                endpoint="/v1/chat/completions",
                completion_window="24h",
                metadata={"job_type": "batch_rubric_generation"},
            )
            logger.info(
                "Created OpenAI Batch batch_id=%s status=%s", batch.id, batch.status
            )
            return batch.id
        except Exception as error:
            raise _map_openai_error(
                error, operation="create_batch_job", model=selected_model
            ) from error

    async def poll_batch_job_status(self, batch_id: str) -> dict[str, Any]:
        """Query OpenAI API for the status of a Batch Job.

        Returns dict with status, output_file_id, completed_count, total_count.
        """
        client = self._require_client()
        try:
            batch = await client.batches.retrieve(batch_id)
            return {
                "status": batch.status,
                "output_file_id": getattr(batch, "output_file_id", None),
                "error_file_id": getattr(batch, "error_file_id", None),
                "completed_count": (
                    batch.request_counts.completed
                    if batch.request_counts is not None
                    else 0
                ),
                "total_count": (
                    batch.request_counts.total
                    if batch.request_counts is not None
                    else 0
                ),
            }
        except Exception as error:
            raise _map_openai_error(
                error, operation="poll_batch_job_status", model=self._chat_model
            ) from error

    async def retrieve_batch_results(self, output_file_id: str) -> dict[str, str]:
        """Download output file from OpenAI Batch API and return map custom_id -> raw_json_text."""
        if not output_file_id:
            raise PermanentJobError("OpenAI Batch output_file_id is empty or None.")
        client = self._require_client()
        try:
            content_resp = await client.files.content(output_file_id)
            if hasattr(content_resp, "text") and isinstance(content_resp.text, str):
                text_content = content_resp.text
            elif hasattr(content_resp, "content") and isinstance(
                content_resp.content, bytes
            ):
                text_content = content_resp.content.decode("utf-8")
            elif hasattr(content_resp, "read"):
                raw = content_resp.read()
                if inspect.isawaitable(raw):
                    raw = await raw
                text_content = (
                    raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
                )
            else:
                text_content = str(content_resp)

            text_lines = text_content.splitlines()

            results: dict[str, str] = {}
            for line in text_lines:
                if not line.strip():
                    continue
                item = json.loads(line)
                custom_id = item.get("custom_id")
                response_body = item.get("response", {}).get("body", {})
                choices = response_body.get("choices", [])
                if choices and custom_id:
                    msg_content = choices[0].get("message", {}).get("content", "")
                    results[custom_id] = msg_content or ""
            return results
        except Exception as error:
            raise _map_openai_error(
                error, operation="retrieve_batch_results", model=self._chat_model
            ) from error

    async def retrieve_batch_errors(self, error_file_id: str) -> str:
        """Download error file from OpenAI Batch API and return raw error contents."""
        if not error_file_id:
            return ""
        client = self._require_client()
        try:
            content_resp = await client.files.content(error_file_id)
            if hasattr(content_resp, "text") and isinstance(content_resp.text, str):
                return content_resp.text
            elif hasattr(content_resp, "content") and isinstance(
                content_resp.content, bytes
            ):
                return content_resp.content.decode("utf-8")
            elif hasattr(content_resp, "read"):
                raw = content_resp.read()
                if inspect.isawaitable(raw):
                    raw = await raw
                return raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
            return str(content_resp)
        except Exception as error:
            logger.warning(
                "Failed to retrieve OpenAI Batch error file %s: %s",
                error_file_id,
                error,
            )
            return str(error)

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
    reasoning_effort: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Build Chat Completions kwargs, omit params the model rejects."""
    params: dict[str, Any] = {"model": model, "store": True, **kwargs}
    if _model_accepts_temperature(model):
        params["temperature"] = temperature
    if reasoning_effort and _model_accepts_reasoning_effort(model):
        params["reasoning_effort"] = reasoning_effort
    return params


def _model_accepts_temperature(model: str) -> bool:
    name = model.strip().lower()
    if name.startswith(("o1", "o3", "o4")):
        return False
    # GPT-6 / Sol family: reasoning models — temperature usually rejected.
    if name.startswith("gpt-6"):
        return False
    # GPT-5.1 allows temperature; earlier GPT-5 snapshots often only accept the default.
    if name.startswith("gpt-5") and not name.startswith("gpt-5.1"):
        return False
    return True


def _model_accepts_reasoning_effort(model: str) -> bool:
    name = model.strip().lower()
    return name.startswith(("gpt-5", "gpt-6", "o1", "o3", "o4"))


def _reasoning_rejects_minimal(model: str) -> bool:
    """Newer GPT-5.x / GPT-6 snapshots reject reasoning_effort=minimal (use none/low/...)."""
    name = model.strip().lower()
    if name.startswith("gpt-5.1"):
        return False
    # gpt-5.2+, gpt-5.4-mini, gpt-6.1-sol, etc.
    return name.startswith(("gpt-5.", "gpt-6"))


def _reasoning_requires_low_floor(model: str) -> bool:
    """gpt-6.1-sol (and peers) reject none/minimal — only low|medium|high|xhigh."""
    return model.strip().lower().startswith("gpt-6")


def _resolve_reasoning_effort(model: str, *, override: str | None = None) -> str | None:
    """Pick a reasoning_effort compatible with the model.

    Env override (OPENAI_REASONING_EFFORT) wins when the model accepts the param,
    with remaps: minimal→none (gpt-5.x) or low (gpt-6); none→low on gpt-6.
    """
    if not _model_accepts_reasoning_effort(model):
        return None
    chosen = (override or "").strip().lower() or None
    if chosen is None:
        if _reasoning_requires_low_floor(model):
            return "low"
        return "none" if _reasoning_rejects_minimal(model) else "minimal"
    if chosen in {"minimal", "none"} and _reasoning_requires_low_floor(model):
        return "low"
    if chosen == "minimal" and _reasoning_rejects_minimal(model):
        return "none"
    return chosen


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
    if isinstance(error, APIStatusError) and _openai_error_code(error) in {
        "insufficient_quota",
        "credit_balance_exhausted",
    }:
        return PermanentJobError(f"OpenAI quota is exhausted ({summary})")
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
