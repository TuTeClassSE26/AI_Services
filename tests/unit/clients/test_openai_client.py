"""Unit tests for OpenAIClient error mapping without calling the network."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.clients.openai_client import (
    OpenAIClient,
    TokenUsage,
    build_multimodal_user_content,
    estimate_cost_usd,
    usage_from_response,
)
from app.core.config import Settings
from app.core.exceptions import JobValidationError, PermanentJobError, RetryableJobError
from openai import (
    APITimeoutError,
    BadRequestError,
    LengthFinishReasonError,
    RateLimitError,
)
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


def test_sdk_retries_are_disabled_in_favor_of_job_retry() -> None:
    with patch("app.clients.openai_client.AsyncOpenAI") as sdk:
        OpenAIClient(_settings())
    assert sdk.call_args.kwargs["max_retries"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("recover", [True, False])
async def test_truncated_output_gets_only_one_correction(recover: bool) -> None:
    completion = SimpleNamespace(usage=None)
    truncated = LengthFinishReasonError(completion=completion)
    parsed = _SampleModel(stem="Complete")
    success = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(parsed=parsed))]
    )
    api = MagicMock()
    api.beta.chat.completions.parse = AsyncMock(
        side_effect=[truncated, success if recover else truncated]
    )
    with patch("app.clients.openai_client.AsyncOpenAI", return_value=api):
        client = OpenAIClient(_settings())
    messages = [{"role": "user", "content": "Grade all checkpoints"}]
    if recover:
        result = await client.create_structured_completion(
            messages=messages, response_model=_SampleModel
        )
        assert result == parsed
    else:
        with pytest.raises(JobValidationError, match="after one correction"):
            await client.create_structured_completion(
                messages=messages, response_model=_SampleModel
            )
    assert api.beta.chat.completions.parse.await_count == 2
    correction = api.beta.chat.completions.parse.call_args.kwargs["messages"]
    assert len(correction) == 2
    assert len(messages) == 1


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
@pytest.mark.parametrize("code", ["credit_balance_exhausted", "insufficient_quota"])
async def test_exhausted_quota_is_permanent(code: str) -> None:
    api = MagicMock()
    api.beta.chat.completions.parse = AsyncMock(
        side_effect=RateLimitError(
            message="You have no credits remaining.",
            response=MagicMock(status_code=429, headers={}),
            body={"error": {"code": code, "message": "You have no credits remaining."}},
        )
    )
    with patch("app.clients.openai_client.AsyncOpenAI", return_value=api):
        client = OpenAIClient(_settings())
    with pytest.raises(PermanentJobError, match="quota is exhausted") as raised:
        await client.create_structured_completion(
            messages=[{"role": "user", "content": "parse"}],
            response_model=_SampleModel,
        )
    assert code in str(raised.value)
    assert api.beta.chat.completions.parse.await_count == 1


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
    assert kwargs["store"] is True
    assert kwargs["reasoning_effort"] == "minimal"


@pytest.mark.asyncio
async def test_structured_completion_stores_response() -> None:
    parsed = _SampleModel(stem="Câu 1")
    choice = SimpleNamespace(message=SimpleNamespace(parsed=parsed))
    api = MagicMock()
    api.beta.chat.completions.parse = AsyncMock(
        return_value=SimpleNamespace(choices=[choice])
    )
    with patch("app.clients.openai_client.AsyncOpenAI", return_value=api):
        client = OpenAIClient(_settings())
    await client.create_structured_completion(
        messages=[{"role": "user", "content": "parse"}],
        response_model=_SampleModel,
    )
    kwargs = api.beta.chat.completions.parse.await_args.kwargs
    assert kwargs["store"] is True
    assert "reasoning_effort" not in kwargs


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
    assert kwargs["store"] is True
    assert kwargs["reasoning_effort"] == "minimal"


@pytest.mark.asyncio
async def test_gpt61_sol_structured_completion_uses_low_reasoning_effort() -> None:
    parsed = _SampleModel(stem="Câu 1")
    choice = SimpleNamespace(message=SimpleNamespace(parsed=parsed))
    api = MagicMock()
    api.beta.chat.completions.parse = AsyncMock(
        return_value=SimpleNamespace(choices=[choice])
    )
    with patch("app.clients.openai_client.AsyncOpenAI", return_value=api):
        client = OpenAIClient(_settings(openai_chat_model="gpt-6.1-sol"))
    await client.create_structured_completion(
        messages=[{"role": "user", "content": "parse"}],
        response_model=_SampleModel,
    )
    kwargs = api.beta.chat.completions.parse.await_args.kwargs
    assert "temperature" not in kwargs
    assert kwargs["reasoning_effort"] == "low"


@pytest.mark.asyncio
async def test_gpt54_structured_completion_uses_none_reasoning_effort() -> None:
    parsed = _SampleModel(stem="Câu 1")
    choice = SimpleNamespace(message=SimpleNamespace(parsed=parsed))
    api = MagicMock()
    api.beta.chat.completions.parse = AsyncMock(
        return_value=SimpleNamespace(choices=[choice])
    )
    with patch("app.clients.openai_client.AsyncOpenAI", return_value=api):
        client = OpenAIClient(_settings(openai_chat_model="gpt-5.4-mini"))
    await client.create_structured_completion(
        messages=[{"role": "user", "content": "parse"}],
        response_model=_SampleModel,
    )
    kwargs = api.beta.chat.completions.parse.await_args.kwargs
    assert kwargs["reasoning_effort"] == "none"


@pytest.mark.asyncio
async def test_reasoning_effort_env_override_is_applied() -> None:
    parsed = _SampleModel(stem="Câu 1")
    choice = SimpleNamespace(message=SimpleNamespace(parsed=parsed))
    api = MagicMock()
    api.beta.chat.completions.parse = AsyncMock(
        return_value=SimpleNamespace(choices=[choice])
    )
    with patch("app.clients.openai_client.AsyncOpenAI", return_value=api):
        client = OpenAIClient(
            _settings(
                openai_chat_model="gpt-5.4-mini",
                openai_reasoning_effort="low",
            )
        )
    await client.create_structured_completion(
        messages=[{"role": "user", "content": "parse"}],
        response_model=_SampleModel,
    )
    kwargs = api.beta.chat.completions.parse.await_args.kwargs
    assert kwargs["reasoning_effort"] == "low"


def test_usage_from_response_reads_prompt_and_cached_tokens() -> None:
    response = SimpleNamespace(
        usage=SimpleNamespace(
            prompt_tokens=1800,
            completion_tokens=220,
            prompt_tokens_details=SimpleNamespace(cached_tokens=1500),
            completion_tokens_details=SimpleNamespace(reasoning_tokens=40),
        )
    )
    usage = usage_from_response(response)
    assert usage == TokenUsage(
        input_tokens=1800,
        output_tokens=220,
        cached_tokens=1500,
        reasoning_tokens=40,
    )


def test_estimate_cost_gpt5_mini_matches_published_rates() -> None:
    usage = TokenUsage(input_tokens=20_000, output_tokens=2_000)
    assert estimate_cost_usd("gpt-5-mini", usage) == pytest.approx(0.009)
    cached = TokenUsage(input_tokens=20_000, output_tokens=0, cached_tokens=15_000)
    assert estimate_cost_usd("gpt-5-mini", cached) == pytest.approx(0.001625)
    assert estimate_cost_usd("unknown-model", usage) is None


@pytest.mark.asyncio
async def test_structured_completion_records_and_logs_usage(
    caplog: pytest.LogCaptureFixture,
) -> None:
    parsed = _SampleModel(stem="Câu 1")
    choice = SimpleNamespace(message=SimpleNamespace(parsed=parsed))
    api = MagicMock()
    api.beta.chat.completions.parse = AsyncMock(
        return_value=SimpleNamespace(
            choices=[choice],
            usage=SimpleNamespace(
                prompt_tokens=100,
                completion_tokens=12,
                prompt_tokens_details=SimpleNamespace(cached_tokens=80),
                completion_tokens_details=None,
            ),
        )
    )
    with patch("app.clients.openai_client.AsyncOpenAI", return_value=api):
        client = OpenAIClient(_settings(openai_chat_model="gpt-5-mini"))
    with caplog.at_level("INFO"):
        await client.create_structured_completion(
            messages=[{"role": "user", "content": "parse"}],
            response_model=_SampleModel,
        )
    assert client.last_usage.input_tokens == 100
    assert client.last_usage.output_tokens == 12
    assert client.last_usage.cached_tokens == 80
    assert "input_tokens=100" in caplog.text
    assert "estimated_cost_usd=" in caplog.text


def test_multimodal_user_content_embeds_image_data_url() -> None:
    parts = build_multimodal_user_content("stem", [("image/png", b"abc")])
    assert parts[0] == {"type": "text", "text": "stem"}
    assert parts[1]["type"] == "image_url"
    assert parts[1]["image_url"]["url"] == "data:image/png;base64,YWJj"


@pytest.mark.asyncio
async def test_openai_batch_api_methods() -> None:
    api = MagicMock()
    api.files.create = AsyncMock(return_value=SimpleNamespace(id="file-input-123"))
    api.batches.create = AsyncMock(
        return_value=SimpleNamespace(id="batch-123", status="validating")
    )
    api.batches.retrieve = AsyncMock(
        return_value=SimpleNamespace(
            status="completed",
            output_file_id="file-output-456",
            error_file_id=None,
            request_counts=SimpleNamespace(completed=1, total=1),
        )
    )

    mock_file_content = MagicMock()
    mock_file_content.read = AsyncMock(
        return_value=b'{"custom_id": "req_1", "response": {"body": {"choices": [{"message": {"content": "{\\"result\\": \\"ok\\"}"}}]}}}\n'
    )
    api.files.content = AsyncMock(return_value=mock_file_content)

    with patch("app.clients.openai_client.AsyncOpenAI", return_value=api):
        client = OpenAIClient(_settings())

    # 1. Test create_batch_job
    batch_id = await client.create_batch_job(
        requests=[
            {
                "custom_id": "req_1",
                "messages": [{"role": "user", "content": "hello"}],
                "response_model": _SampleModel,
            }
        ]
    )
    assert batch_id == "batch-123"
    api.files.create.assert_called_once()
    api.batches.create.assert_called_once()

    # 2. Test poll_batch_job_status
    status_info = await client.poll_batch_job_status("batch-123")
    assert status_info["status"] == "completed"
    assert status_info["output_file_id"] == "file-output-456"

    # 3. Test retrieve_batch_results
    results = await client.retrieve_batch_results("file-output-456")
    assert results["req_1"] == '{"result": "ok"}'
