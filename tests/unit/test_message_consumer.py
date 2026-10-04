"""Unit tests for RabbitMQ dispatch configuration."""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.core.config import Settings
from app.messaging.consumer import MessageConsumer
from app.messaging.rabbitmq import RabbitMQConnection
from app.schemas.exam_imports import (
    EXAM_IMPORT_REQUESTED_ROUTING_KEY,
    ExamImportRequested,
    ObjectStorageReference,
    SourceDocumentType,
)


def create_consumer(max_retries: int | None = None) -> MessageConsumer:
    settings = Settings()
    return MessageConsumer(
        RabbitMQConnection(settings),
        queue_name=settings.rabbitmq_exam_import_queue,
        retry_exchange_name=settings.rabbitmq_retry_exchange,
        max_retries=(
            settings.rabbitmq_max_retries if max_retries is None else max_retries
        ),
    )


def create_job() -> ExamImportRequested:
    return ExamImportRequested(
        document_id=uuid4(),
        tenant_id=uuid4(),
        source=ObjectStorageReference(key="imports/job/source.pdf"),
        source_type=SourceDocumentType.PDF,
        original_file_name="source.pdf",
    )


def create_message(
    job: ExamImportRequested, headers: dict | None = None
) -> SimpleNamespace:
    return SimpleNamespace(
        routing_key=EXAM_IMPORT_REQUESTED_ROUTING_KEY,
        body=job.model_dump_json(by_alias=True).encode("utf-8"),
        headers=headers or {},
        content_type="application/json",
        content_encoding="utf-8",
        message_id=str(job.message_id),
        correlation_id=job.correlation_id,
        type="ExamImportRequested",
        app_id="backend",
        ack=AsyncMock(),
        reject=AsyncMock(),
    )


def test_duplicate_routing_key_registration_is_rejected() -> None:
    consumer = create_consumer()

    async def handler(message: ExamImportRequested) -> None:
        del message

    consumer.register_handler(
        "exam.import.requested.v1",
        ExamImportRequested,
        handler,
    )

    with pytest.raises(ValueError, match="already registered"):
        consumer.register_handler(
            "exam.import.requested.v1",
            ExamImportRequested,
            handler,
        )


@pytest.mark.parametrize(
    ("raw_value", "expected"),
    [(None, 0), ("invalid", 0), (-1, 0), ("2", 2)],
)
def test_retry_count_is_safely_parsed(raw_value: object, expected: int) -> None:
    headers = {} if raw_value is None else {"x-retry-count": raw_value}
    message = SimpleNamespace(headers=headers)

    assert MessageConsumer._retry_count(message) == expected


@pytest.mark.asyncio
async def test_successful_message_is_acknowledged_after_handler() -> None:
    consumer = create_consumer()
    job = create_job()
    message = create_message(job)
    received: list[ExamImportRequested] = []

    async def handler(command: ExamImportRequested) -> None:
        received.append(command)

    consumer.register_handler(
        EXAM_IMPORT_REQUESTED_ROUTING_KEY,
        ExamImportRequested,
        handler,
    )

    await consumer._handle_message(message)

    assert received[0].job_id == job.job_id
    message.ack.assert_awaited_once()
    message.reject.assert_not_awaited()


@pytest.mark.asyncio
async def test_transient_failure_is_republished_before_original_is_acked() -> None:
    consumer = create_consumer(max_retries=3)
    consumer._retry_exchange = AsyncMock()
    job = create_job()
    message = create_message(job)

    async def handler(command: ExamImportRequested) -> None:
        del command
        raise TimeoutError("provider timeout")

    consumer.register_handler(
        EXAM_IMPORT_REQUESTED_ROUTING_KEY,
        ExamImportRequested,
        handler,
    )

    await consumer._handle_message(message)

    consumer._retry_exchange.publish.assert_awaited_once()
    retry_message = consumer._retry_exchange.publish.await_args.args[0]
    assert retry_message.headers["x-retry-count"] == 1
    message.ack.assert_awaited_once()
    message.reject.assert_not_awaited()


@pytest.mark.asyncio
async def test_exhausted_retry_publishes_failure_and_dead_letters() -> None:
    consumer = create_consumer(max_retries=0)
    job = create_job()
    message = create_message(job)
    failure_handler = AsyncMock()

    async def handler(command: ExamImportRequested) -> None:
        del command
        raise TimeoutError("provider timeout")

    consumer.register_handler(
        EXAM_IMPORT_REQUESTED_ROUTING_KEY,
        ExamImportRequested,
        handler,
        failure_handler,
    )

    await consumer._handle_message(message)

    failure_handler.assert_awaited_once()
    message.reject.assert_awaited_once_with(requeue=False)
    message.ack.assert_not_awaited()


@pytest.mark.asyncio
async def test_retry_header_advances_and_exhausted_message_is_not_republished():
    consumer = create_consumer(max_retries=2)
    consumer._retry_exchange = AsyncMock()
    job = create_job()
    handler = AsyncMock(side_effect=TimeoutError("provider timeout"))
    failure = AsyncMock()
    consumer.register_handler(
        EXAM_IMPORT_REQUESTED_ROUTING_KEY, ExamImportRequested, handler, failure
    )
    first = create_message(job, {"x-retry-count": 1})
    await consumer._handle_message(first)
    retried = consumer._retry_exchange.publish.await_args.args[0]
    assert retried.headers["x-retry-count"] == 2
    assert retried.body == first.body
    consumer._retry_exchange.publish.reset_mock()
    final = create_message(job, dict(retried.headers))
    await consumer._handle_message(final)
    consumer._retry_exchange.publish.assert_not_awaited()
    failure.assert_awaited_once()
    final.reject.assert_awaited_once_with(requeue=False)


@pytest.mark.asyncio
async def test_completed_duplicate_is_acked_but_changed_command_runs():
    consumer = create_consumer()
    handler = AsyncMock()
    consumer.register_handler(
        EXAM_IMPORT_REQUESTED_ROUTING_KEY, ExamImportRequested, handler
    )
    job = create_job()
    await consumer._handle_message(create_message(job))
    duplicate = create_message(job, {"x-retry-count": 2})
    await consumer._handle_message(duplicate)
    duplicate.ack.assert_awaited_once()
    assert handler.await_count == 1
    changed = job.model_copy(update={"original_file_name": "changed.pdf"})
    await consumer._handle_message(create_message(changed))
    assert handler.await_count == 2
