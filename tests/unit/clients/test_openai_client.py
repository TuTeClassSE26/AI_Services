"""Unit tests for OpenAIClient error mapping without calling the network."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.clients.openai_client import OpenAIClient
from app.core.config import Settings
from app.core.exceptions import PermanentJobError, RetryableJobError
from openai import APITimeoutError, BadRequestError, RateLimitError
from pydantic import BaseModel


class _SampleModel(BaseModel):
    stem: str


def _settings(**overrides: object) -> Settings:
    values = {
        "_env_file": None,
        "openai_api_key": "sk-test",
        "openai_chat_model": "gpt-4o-mini",
    }
    values.update(overrides)
    return Settings(**values)


@pytest.mark.asyncio
async def test_missing_api_key_is_permanent() -> None:
    client = OpenAIClient(_settings(openai_api_key=None))
    with pytest.raises(PermanentJobError, match="not configured"):
        await client.create_structured_completion(
            messages=[{"role": "user", "content": "hi"}],
            response_model=_SampleModel,
        )


@pytest.mark.asyncio
async def test_structured_completion_returns_parsed_model() -> None:
    parsed = _SampleModel(stem="Câu 1")
    choice = SimpleNamespace(message=SimpleNamespace(parsed=parsed))
    api = MagicMock()
    api.beta.chat.completions.parse = AsyncMock(
        return_value=SimpleNamespace(choices=[choice])
    )
    with patch("app.clients.openai_client.AsyncOpenAI", return_value=api):
        client = OpenAIClient(_settings())
    result = await client.create_structured_completion(
        messages=[{"role": "user", "content": "parse"}],
        response_model=_SampleModel,
    )
    assert result.stem == "Câu 1"


@pytest.mark.asyncio
async def test_timeout_is_retryable() -> None:
    api = MagicMock()
    api.beta.chat.completions.parse = AsyncMock(
        side_effect=APITimeoutError(request=MagicMock())
    )
    with patch("app.clients.openai_client.AsyncOpenAI", return_value=api):
        client = OpenAIClient(_settings())
    with pytest.raises(RetryableJobError, match="transiently"):
        await client.create_structured_completion(
            messages=[{"role": "user", "content": "parse"}],
            response_model=_SampleModel,
        )


@pytest.mark.asyncio
async def test_rate_limit_is_retryable() -> None:
    api = MagicMock()
    api.chat.completions.parse = None
    api.beta.chat.completions.parse = AsyncMock(
        side_effect=RateLimitError(
            message="slow down",
            response=MagicMock(status_code=429, headers={}),
            body=None,
        )
    )
    with patch("app.clients.openai_client.AsyncOpenAI", return_value=api):
        client = OpenAIClient(_settings())
    with pytest.raises(RetryableJobError):
        await client.create_structured_completion(
            messages=[{"role": "user", "content": "parse"}],
            response_model=_SampleModel,
        )


@pytest.mark.asyncio
async def test_bad_request_is_permanent_and_keeps_provider_message() -> None:
    api = MagicMock()
    api.beta.chat.completions.parse = AsyncMock(
        side_effect=BadRequestError(
            message="Invalid schema for response_format",
            response=MagicMock(status_code=400, headers={}),
            body={
                "error": {
                    "message": "Invalid schema for response_format: additionalProperties",
                    "type": "invalid_request_error",
                    "param": "response_format",
                    "code": "invalid_json_schema",
                }
            },
        )
    )
    with patch("app.clients.openai_client.AsyncOpenAI", return_value=api):
        client = OpenAIClient(_settings())
    with pytest.raises(
        PermanentJobError,
        match="invalid_json_schema",
    ) as raised:
        await client.create_structured_completion(
            messages=[{"role": "user", "content": "parse"}],
            response_model=_SampleModel,
        )
    assert "Invalid schema for response_format" in str(raised.value)
    assert "status=400" in str(raised.value)
    assert "model=gpt-4o-mini" in str(raised.value)


@pytest.mark.asyncio
async def test_gpt5_structured_completion_omits_temperature() -> None:
    parsed = _SampleModel(stem="Câu 1")
    choice = SimpleNamespace(message=SimpleNamespace(parsed=parsed))
    api = MagicMock()
    api.beta.chat.completions.parse = AsyncMock(
        return_value=SimpleNamespace(choices=[choice])
    )
    with patch("app.clients.openai_client.AsyncOpenAI", return_value=api):
        client = OpenAIClient(_settings(openai_chat_model="gpt-5-mini"))
    await client.create_structured_completion(
        messages=[{"role": "user", "content": "parse"}],
        response_model=_SampleModel,
    )
    kwargs = api.beta.chat.completions.parse.await_args.kwargs
    assert kwargs["model"] == "gpt-5-mini"
    assert "temperature" not in kwargs


@pytest.mark.asyncio
async def test_gpt51_structured_completion_keeps_temperature() -> None:
    parsed = _SampleModel(stem="Câu 1")
    choice = SimpleNamespace(message=SimpleNamespace(parsed=parsed))
    api = MagicMock()
    api.beta.chat.completions.parse = AsyncMock(
        return_value=SimpleNamespace(choices=[choice])
    )
    with patch("app.clients.openai_client.AsyncOpenAI", return_value=api):
        client = OpenAIClient(_settings(openai_chat_model="gpt-5.1-mini"))
    await client.create_structured_completion(
        messages=[{"role": "user", "content": "parse"}],
        response_model=_SampleModel,
    )
    kwargs = api.beta.chat.completions.parse.await_args.kwargs
    assert kwargs["temperature"] == 0.0
