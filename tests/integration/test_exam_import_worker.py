"""Integration tests for the exam import worker runtime and messaging pipeline."""

from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from aio_pika import IncomingMessage, Message
from app.core.config import Settings
from app.core.exceptions import PermanentJobError, RetryableJobError
from app.messaging.consumer import MessageConsumer
from app.messaging.publisher import MessagePublisher
from app.messaging.rabbitmq import RabbitMQConnection
from app.schemas.exam_imports import (
    EXAM_IMPORT_COMPLETED_ROUTING_KEY,
    EXAM_IMPORT_FAILED_ROUTING_KEY,
    EXAM_IMPORT_PROGRESS_ROUTING_KEY,
    EXAM_IMPORT_REQUESTED_ROUTING_KEY,
    ExamImportCompleted,
    ExamImportFailed,
    ExamImportRequested,
    ObjectStorageReference,
    SourceDocumentType,
)
from app.workers.composition import (
    build_fake_exam_import_pipeline,
    build_worker_runtime,
)
from app.workers.handlers.exam_import_handler import ExamImportHandler


def _make_incoming_message(
    body: bytes,
    routing_key: str = EXAM_IMPORT_REQUESTED_ROUTING_KEY,
    retry_count: int = 0,
) -> AsyncMock:
    """Create a mock IncomingMessage with aio_pika behavior."""
    msg = AsyncMock(spec=IncomingMessage)
    msg.body = body
    msg.routing_key = routing_key
    msg.headers = {"x-retry-count": retry_count} if retry_count > 0 else {}
    msg.content_type = "application/json"
    msg.content_encoding = "utf-8"
    msg.message_id = "msg-123"
    msg.correlation_id = "corr-123"
    msg.type = "ExamImportRequested"
    msg.app_id = "tuteclass-ai-services"
    return msg


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        app_name="tuteclass-ai-services-test",
        rabbitmq_url="amqp://guest:guest@localhost:5672/",
        rabbitmq_max_retries=2,
    )


@pytest.fixture
def mock_rabbitmq_connection() -> AsyncMock:
    conn = AsyncMock(spec=RabbitMQConnection)
    conn.channel = AsyncMock()
    conn.channel.is_closed = False
    return conn


@pytest.mark.asyncio
async def test_worker_handle_success_publishes_progress_and_completed_and_acks(
    test_settings: Settings,
    mock_rabbitmq_connection: AsyncMock,
) -> None:
    """Verify that a successful job run publishes progress & completion events and ACKs."""
    pipeline = build_fake_exam_import_pipeline()
    publisher = MessagePublisher(
        mock_rabbitmq_connection,
        test_settings.rabbitmq_event_exchange,
    )
    handler = ExamImportHandler(pipeline=pipeline, event_publisher=publisher)

    published_messages: list[tuple[str, object]] = []

    async def mock_publish(routing_key: str, message: object) -> None:
        published_messages.append((routing_key, message))

    publisher.publish = AsyncMock(side_effect=mock_publish)  # type: ignore[method-assign]

    consumer = MessageConsumer(
        connection=mock_rabbitmq_connection,
        queue_name=test_settings.rabbitmq_exam_import_queue,
        retry_exchange_name=test_settings.rabbitmq_retry_exchange,
        max_retries=test_settings.rabbitmq_max_retries,
    )
    consumer.register_handler(
        EXAM_IMPORT_REQUESTED_ROUTING_KEY,
        ExamImportRequested,
        handler.handle,
        handler.handle_terminal_failure,
    )

    job = ExamImportRequested(
        document_id=uuid4(),
        tenant_id=uuid4(),
        source=ObjectStorageReference(key="imports/job-1/original.pdf"),
        source_type=SourceDocumentType.PDF,
        original_file_name="test_exam.pdf",
    )
    incoming = _make_incoming_message(
        job.model_dump_json(by_alias=True).encode("utf-8")
    )

    await consumer._handle_message(incoming)

    # Verify message was ACKed
    incoming.ack.assert_awaited_once()
    incoming.reject.assert_not_called()

    # Verify events published: 9 progress events + 1 completed event
    assert len(published_messages) == 10
    progress_events = [
        msg for rk, msg in published_messages if rk == EXAM_IMPORT_PROGRESS_ROUTING_KEY
    ]
    completed_events = [
        msg for rk, msg in published_messages if rk == EXAM_IMPORT_COMPLETED_ROUTING_KEY
    ]

    assert len(progress_events) == 9
    assert len(completed_events) == 1
    completed = completed_events[0]
    assert isinstance(completed, ExamImportCompleted)
    assert completed.job_id == job.job_id
    assert completed.document_id == job.document_id
    assert completed.status == "reviewRequired"


@pytest.mark.asyncio
async def test_worker_handle_permanent_error_publishes_failed_and_rejects(
    test_settings: Settings,
    mock_rabbitmq_connection: AsyncMock,
) -> None:
    """Verify permanent error (e.g. invalid document/keys) immediately fails and sends to DLQ without retry."""
    pipeline = build_fake_exam_import_pipeline()
    pipeline.run = AsyncMock(side_effect=PermanentJobError("File corrupted or invalid"))  # type: ignore[method-assign]

    publisher = MessagePublisher(
        mock_rabbitmq_connection,
        test_settings.rabbitmq_event_exchange,
    )
    handler = ExamImportHandler(pipeline=pipeline, event_publisher=publisher)

    published_messages: list[tuple[str, object]] = []

    async def mock_publish(routing_key: str, message: object) -> None:
        published_messages.append((routing_key, message))

    publisher.publish = AsyncMock(side_effect=mock_publish)  # type: ignore[method-assign]

    consumer = MessageConsumer(
        connection=mock_rabbitmq_connection,
        queue_name=test_settings.rabbitmq_exam_import_queue,
        retry_exchange_name=test_settings.rabbitmq_retry_exchange,
        max_retries=test_settings.rabbitmq_max_retries,
    )
    consumer.register_handler(
        EXAM_IMPORT_REQUESTED_ROUTING_KEY,
        ExamImportRequested,
        handler.handle,
        handler.handle_terminal_failure,
    )

    job = ExamImportRequested(
        document_id=uuid4(),
        tenant_id=uuid4(),
        source=ObjectStorageReference(key="imports/job-corrupt/original.pdf"),
        source_type=SourceDocumentType.PDF,
        original_file_name="corrupt.pdf",
    )
    incoming = _make_incoming_message(
        job.model_dump_json(by_alias=True).encode("utf-8")
    )

    await consumer._handle_message(incoming)

    # Permanent error must reject without requeue (send to dead-letter exchange)
    incoming.reject.assert_awaited_once_with(requeue=False)
    incoming.ack.assert_not_called()

    # Failed event must be published
    failed_events = [
        msg for rk, msg in published_messages if rk == EXAM_IMPORT_FAILED_ROUTING_KEY
    ]
    assert len(failed_events) == 1
    failed = failed_events[0]
    assert isinstance(failed, ExamImportFailed)
    assert failed.job_id == job.job_id
    assert failed.error_code == "PermanentJobError"
    assert "File corrupted" in failed.error_message


@pytest.mark.asyncio
async def test_worker_handle_transient_error_schedules_retry(
    test_settings: Settings,
    mock_rabbitmq_connection: AsyncMock,
) -> None:
    """Verify transient error under max_retries publishes to retry exchange and ACKs original."""
    pipeline = build_fake_exam_import_pipeline()
    pipeline.run = AsyncMock(side_effect=RetryableJobError("Azure timeout transient error"))  # type: ignore[method-assign]

    publisher = MessagePublisher(
        mock_rabbitmq_connection,
        test_settings.rabbitmq_event_exchange,
    )
    handler = ExamImportHandler(pipeline=pipeline, event_publisher=publisher)

    consumer = MessageConsumer(
        connection=mock_rabbitmq_connection,
        queue_name=test_settings.rabbitmq_exam_import_queue,
        retry_exchange_name=test_settings.rabbitmq_retry_exchange,
        max_retries=2,
    )
    mock_retry_exchange = AsyncMock()
    consumer._retry_exchange = mock_retry_exchange

    consumer.register_handler(
        EXAM_IMPORT_REQUESTED_ROUTING_KEY,
        ExamImportRequested,
        handler.handle,
        handler.handle_terminal_failure,
    )

    job = ExamImportRequested(
        document_id=uuid4(),
        tenant_id=uuid4(),
        source=ObjectStorageReference(key="imports/job-timeout/original.pdf"),
        source_type=SourceDocumentType.PDF,
        original_file_name="timeout.pdf",
    )
    incoming = _make_incoming_message(
        job.model_dump_json(by_alias=True).encode("utf-8"),
        retry_count=0,
    )

    await consumer._handle_message(incoming)

    # Must publish to retry exchange with x-retry-count = 1
    mock_retry_exchange.publish.assert_awaited_once()
    published_retry_msg: Message = mock_retry_exchange.publish.call_args[0][0]
    assert published_retry_msg.headers["x-retry-count"] == 1

    # Original message acknowledged once retry message is safely published
    incoming.ack.assert_awaited_once()
    incoming.reject.assert_not_called()


@pytest.mark.asyncio
async def test_worker_handle_exhausted_retries_publishes_failed_and_rejects(
    test_settings: Settings,
    mock_rabbitmq_connection: AsyncMock,
) -> None:
    """Verify that when max retries are exceeded, the worker publishes failed event and dead-letters."""
    pipeline = build_fake_exam_import_pipeline()
    pipeline.run = AsyncMock(side_effect=RetryableJobError("Persistent timeout"))  # type: ignore[method-assign]

    publisher = MessagePublisher(
        mock_rabbitmq_connection,
        test_settings.rabbitmq_event_exchange,
    )
    handler = ExamImportHandler(pipeline=pipeline, event_publisher=publisher)

    published_messages: list[tuple[str, object]] = []

    async def mock_publish(routing_key: str, message: object) -> None:
        published_messages.append((routing_key, message))

    publisher.publish = AsyncMock(side_effect=mock_publish)  # type: ignore[method-assign]

    consumer = MessageConsumer(
        connection=mock_rabbitmq_connection,
        queue_name=test_settings.rabbitmq_exam_import_queue,
        retry_exchange_name=test_settings.rabbitmq_retry_exchange,
        max_retries=2,
    )
    consumer.register_handler(
        EXAM_IMPORT_REQUESTED_ROUTING_KEY,
        ExamImportRequested,
        handler.handle,
        handler.handle_terminal_failure,
    )

    job = ExamImportRequested(
        document_id=uuid4(),
        tenant_id=uuid4(),
        source=ObjectStorageReference(key="imports/job-exhausted/original.pdf"),
        source_type=SourceDocumentType.PDF,
        original_file_name="exhausted.pdf",
    )
    # Incoming message already retried 2 times (max_retries=2)
    incoming = _make_incoming_message(
        job.model_dump_json(by_alias=True).encode("utf-8"),
        retry_count=2,
    )

    await consumer._handle_message(incoming)

    # Should reject to DLQ
    incoming.reject.assert_awaited_once_with(requeue=False)
    incoming.ack.assert_not_called()

    # Should emit failure event
    failed_events = [
        msg for rk, msg in published_messages if rk == EXAM_IMPORT_FAILED_ROUTING_KEY
    ]
    assert len(failed_events) == 1
    failed = failed_events[0]
    assert isinstance(failed, ExamImportFailed)
    assert failed.job_id == job.job_id


@pytest.mark.asyncio
async def test_worker_invalid_payload_schema_rejects_immediately(
    test_settings: Settings,
    mock_rabbitmq_connection: AsyncMock,
) -> None:
    """Verify that an unparseable malformed JSON payload is rejected immediately."""
    pipeline = build_fake_exam_import_pipeline()
    publisher = MessagePublisher(
        mock_rabbitmq_connection,
        test_settings.rabbitmq_event_exchange,
    )
    handler = ExamImportHandler(pipeline=pipeline, event_publisher=publisher)

    consumer = MessageConsumer(
        connection=mock_rabbitmq_connection,
        queue_name=test_settings.rabbitmq_exam_import_queue,
        retry_exchange_name=test_settings.rabbitmq_retry_exchange,
        max_retries=test_settings.rabbitmq_max_retries,
    )
    consumer.register_handler(
        EXAM_IMPORT_REQUESTED_ROUTING_KEY,
        ExamImportRequested,
        handler.handle,
        handler.handle_terminal_failure,
    )

    incoming = _make_incoming_message(b'{"invalid": "schema"}')

    await consumer._handle_message(incoming)

    incoming.reject.assert_awaited_once_with(requeue=False)
    incoming.ack.assert_not_called()


@pytest.mark.asyncio
async def test_worker_runtime_lifecycle(test_settings: Settings) -> None:
    """Verify runtime start, topology declaration, and graceful close lifecycle."""
    pipeline = build_fake_exam_import_pipeline()

    with (
        patch("app.workers.runtime.RabbitMQConnection") as mock_conn_cls,
        patch(
            "app.workers.runtime.declare_topology", new_callable=AsyncMock
        ) as mock_decl,
    ):
        mock_conn = AsyncMock()
        mock_conn.channel = AsyncMock()
        mock_conn_cls.return_value = mock_conn

        runtime = build_worker_runtime(test_settings, pipeline)

        runtime._exam_consumer = AsyncMock()
        runtime._essay_consumer = AsyncMock()
        runtime._content_consumer = AsyncMock()

        await runtime.start()
        mock_conn.connect.assert_awaited_once()
        mock_decl.assert_awaited_once()
        runtime._exam_consumer.start.assert_awaited_once()
        runtime._essay_consumer.start.assert_awaited_once()
        runtime._content_consumer.start.assert_awaited_once()

        await runtime.close()
        runtime._exam_consumer.stop.assert_awaited_once()
        runtime._essay_consumer.stop.assert_awaited_once()
        runtime._content_consumer.stop.assert_awaited_once()
        mock_conn.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_worker_handle_duplicate_job_id_is_idempotent(
    test_settings: Settings,
    mock_rabbitmq_connection: AsyncMock,
) -> None:
    """Verify that processing the same job message multiple times succeeds idempotently and ACKs each time."""
    pipeline = build_fake_exam_import_pipeline()
    publisher = MessagePublisher(
        mock_rabbitmq_connection,
        test_settings.rabbitmq_event_exchange,
    )
    handler = ExamImportHandler(pipeline=pipeline, event_publisher=publisher)

    published_messages: list[tuple[str, object]] = []

    async def mock_publish(routing_key: str, message: object) -> None:
        published_messages.append((routing_key, message))

    publisher.publish = AsyncMock(side_effect=mock_publish)  # type: ignore[method-assign]

    consumer = MessageConsumer(
        connection=mock_rabbitmq_connection,
        queue_name=test_settings.rabbitmq_exam_import_queue,
        retry_exchange_name=test_settings.rabbitmq_retry_exchange,
        max_retries=test_settings.rabbitmq_max_retries,
    )
    consumer.register_handler(
        EXAM_IMPORT_REQUESTED_ROUTING_KEY,
        ExamImportRequested,
        handler.handle,
        handler.handle_terminal_failure,
    )

    job = ExamImportRequested(
        document_id=uuid4(),
        tenant_id=uuid4(),
        source=ObjectStorageReference(key="imports/job-duplicate/original.pdf"),
        source_type=SourceDocumentType.PDF,
        original_file_name="duplicate_test.pdf",
    )
    incoming1 = _make_incoming_message(
        job.model_dump_json(by_alias=True).encode("utf-8")
    )
    incoming2 = _make_incoming_message(
        job.model_dump_json(by_alias=True).encode("utf-8")
    )

    # First delivery
    await consumer._handle_message(incoming1)
    incoming1.ack.assert_awaited_once()

    # Redelivery of identical job
    await consumer._handle_message(incoming2)
    incoming2.ack.assert_awaited_once()

    completed_events = [
        msg for rk, msg in published_messages if rk == EXAM_IMPORT_COMPLETED_ROUTING_KEY
    ]
    assert len(completed_events) == 2
    assert completed_events[0].job_id == job.job_id
    assert completed_events[1].job_id == job.job_id
