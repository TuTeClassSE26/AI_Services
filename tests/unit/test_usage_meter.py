"""AI usage metering: totals, header transport, consumer/publisher/HTTP wiring."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.clients.openai_client import TokenUsage, meter_usage
from app.core import usage_meter
from app.core.usage_meter import UsageMeter, metering, record_usage
from app.messaging.publisher import MessagePublisher
from app.schemas.exam_imports import (
    EXAM_IMPORT_REQUESTED_ROUTING_KEY,
    ExamImportRequested,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.unit.test_message_consumer import create_consumer, create_job, create_message


def test_record_usage_outside_metering_is_noop() -> None:
    record_usage(input_tokens=10, output_tokens=5, cost_usd=0.1)

    assert usage_meter.current_meter() is None


def test_meter_accumulates_priced_and_unpriced_usage() -> None:
    with metering() as meter:
        record_usage(
            input_tokens=100, output_tokens=50, cached_tokens=20, cost_usd=0.002
        )
        record_usage(input_tokens=10, output_tokens=5, cost_usd=None)

    assert meter.input_tokens == 110
    assert meter.output_tokens == 55
    assert meter.cached_tokens == 20
    assert meter.cost_usd == pytest.approx(0.002)
    assert meter.unpriced_tokens == 15


def test_meter_usage_prices_known_models() -> None:
    with metering() as meter:
        meter_usage("gpt-4o-mini", TokenUsage(input_tokens=1_000_000, output_tokens=0))
        meter_usage("some-unknown-model", TokenUsage(input_tokens=7, output_tokens=3))

    assert meter.cost_usd == pytest.approx(0.15)
    assert meter.unpriced_tokens == 10


def test_headers_round_trip_and_bad_values_count_as_zero() -> None:
    original = UsageMeter(job_id="job-1")
    original.add(input_tokens=12, output_tokens=8, cached_tokens=2, cost_usd=0.5)

    restored = UsageMeter.from_headers(original.to_headers(), job_id="job-1")

    assert (restored.input_tokens, restored.output_tokens, restored.cached_tokens) == (
        12,
        8,
        2,
    )
    assert restored.cost_usd == pytest.approx(0.5)
    assert original.to_headers()[usage_meter.HEADER_JOB_ID] == "job-1"

    broken = UsageMeter.from_headers(
        {usage_meter.HEADER_INPUT_TOKENS: "x", usage_meter.HEADER_COST_USD: "-1"}
    )
    assert broken.input_tokens == 0
    assert broken.cost_usd == 0


@pytest.mark.asyncio
async def test_consumer_meters_job_and_retry_carries_usage() -> None:
    consumer = create_consumer(max_retries=3)
    consumer._retry_exchange = AsyncMock()
    job = create_job()
    seen: list[UsageMeter | None] = []

    async def handler(command: ExamImportRequested) -> None:
        del command
        seen.append(usage_meter.current_meter())
        record_usage(input_tokens=40, output_tokens=10, cost_usd=0.01)
        raise TimeoutError("provider timeout")

    consumer.register_handler(
        EXAM_IMPORT_REQUESTED_ROUTING_KEY, ExamImportRequested, handler
    )
    previous_attempt = UsageMeter()
    previous_attempt.add(input_tokens=60, output_tokens=0, cost_usd=0.02)

    await consumer._handle_message(
        create_message(job, headers=previous_attempt.to_headers())
    )

    assert seen[0] is not None
    assert seen[0].job_id == str(job.job_id)
    assert seen[0].request_id == str(job.message_id)
    retry_headers = consumer._retry_exchange.publish.await_args.args[0].headers
    assert retry_headers[usage_meter.HEADER_REQUEST_ID] == str(job.message_id)
    assert retry_headers["x-retry-count"] == 1
    assert retry_headers[usage_meter.HEADER_INPUT_TOKENS] == "100"
    assert float(retry_headers[usage_meter.HEADER_COST_USD]) == pytest.approx(0.03)
    assert usage_meter.current_meter() is None


@pytest.mark.asyncio
async def test_publisher_attaches_active_usage_to_events() -> None:
    exchange = AsyncMock()
    channel = SimpleNamespace(get_exchange=AsyncMock(return_value=exchange))
    publisher = MessagePublisher(SimpleNamespace(channel=channel), "tuteclass.events")
    event = create_job()

    with metering(UsageMeter(job_id="job-9")):
        record_usage(input_tokens=5, output_tokens=5, cost_usd=0.001)
        await publisher.publish("exam.import.completed.v1", event)
    await publisher.publish("exam.import.completed.v1", event)

    metered, plain = (call.args[0] for call in exchange.publish.await_args_list)
    assert metered.headers[usage_meter.HEADER_OUTPUT_TOKENS] == "5"
    assert metered.headers[usage_meter.HEADER_JOB_ID] == "job-9"
    assert metered.headers["schema-version"] == 1
    assert usage_meter.HEADER_INPUT_TOKENS not in plain.headers


def test_http_middleware_reports_usage_headers() -> None:
    from app.api.usage_middleware import ai_usage_headers

    app = FastAPI()
    app.middleware("http")(ai_usage_headers)

    @app.get("/ai")
    async def ai_route() -> dict[str, str]:
        record_usage(input_tokens=30, output_tokens=20, cost_usd=0.004)
        return {"ok": "yes"}

    @app.get("/plain")
    async def plain_route() -> dict[str, str]:
        return {"ok": "yes"}

    client = TestClient(app)
    ai = client.get("/ai")
    plain = client.get("/plain")

    assert ai.headers[usage_meter.HEADER_INPUT_TOKENS] == "30"
    assert float(ai.headers[usage_meter.HEADER_COST_USD]) == pytest.approx(0.004)
    assert usage_meter.HEADER_INPUT_TOKENS not in plain.headers
