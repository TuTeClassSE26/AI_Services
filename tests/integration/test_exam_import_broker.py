"""Live RabbitMQ tests for exam import using the fake pipeline.

Requires a broker at RABBITMQ_URL (Compose: localhost:5672). Skip otherwise.

    pytest -m requires_broker
"""

from __future__ import annotations

import asyncio
import socket
from urllib.parse import urlparse
from uuid import uuid4

import pytest
from app.core.config import Settings
from app.core.exceptions import PermanentJobError, RetryableJobError
from app.messaging.publisher import MessagePublisher
from app.messaging.topology import declare_topology
from app.pipelines.exam_import_pipeline import ExamImportPipeline
from app.schemas.exam_imports import (
    EXAM_IMPORT_COMPLETED_ROUTING_KEY,
    EXAM_IMPORT_FAILED_ROUTING_KEY,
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

pytestmark = [pytest.mark.integration, pytest.mark.requires_broker]


def _probe_broker(url: str) -> bool:
    parsed = urlparse(url)
    host = parsed.hostname or "localhost"
    port = parsed.port or 5672
    try:
        with socket.create_connection((host, port), timeout=2):
            return True
    except OSError:
        return False


@pytest.fixture(scope="module")
def broker_url() -> str:
    url = Settings().rabbitmq_url
    if not _probe_broker(url):
        pytest.skip(f"RabbitMQ is not reachable at {url}")
    return url


def _isolated_settings(broker_url: str, *, max_retries: int) -> Settings:
    suffix = uuid4().hex[:10]
    return Settings(
        rabbitmq_url=broker_url,
        rabbitmq_command_exchange=f"tuteclass.ai.commands.p0.{suffix}",
        rabbitmq_event_exchange=f"tuteclass.ai.events.p0.{suffix}",
        rabbitmq_retry_exchange=f"tuteclass.ai.retry.p0.{suffix}",
        rabbitmq_dead_letter_exchange=f"tuteclass.ai.dead-letter.p0.{suffix}",
        rabbitmq_exam_import_queue=f"ai.exam-import.p0.{suffix}",
        rabbitmq_exam_import_retry_queue=f"ai.exam-import.retry.p0.{suffix}",
        rabbitmq_content_process_queue=f"ai.content-process.p0.{suffix}",
        rabbitmq_content_process_retry_queue=f"ai.content-process.retry.p0.{suffix}",
        rabbitmq_question_edit_queue=f"ai.question-edit.p0.{suffix}",
        rabbitmq_question_edit_retry_queue=f"ai.question-edit.retry.p0.{suffix}",
        rabbitmq_document_preview_queue=f"ai.document-preview.p0.{suffix}",
        rabbitmq_document_preview_retry_queue=f"ai.document-preview.retry.p0.{suffix}",
        rabbitmq_dead_letter_queue=f"ai.dead-letter.p0.{suffix}",
        rabbitmq_retry_delay_ms=1000,
        rabbitmq_max_retries=max_retries,
        exam_import_pipeline_mode="fake",
    )


def _command() -> ExamImportRequested:
    return ExamImportRequested(
        document_id=uuid4(),
        tenant_id=uuid4(),
        source=ObjectStorageReference(key="imports/smoke/original.pdf"),
        source_type=SourceDocumentType.PDF,
        original_file_name="sample_text.pdf",
        correlation_id="broker-p0",
    )


class _FlakyPipeline:
    def __init__(self, inner: ExamImportPipeline, fail_times: int) -> None:
        self._inner = inner
        self._fail_times = fail_times
        self.calls = 0

    async def run(self, job, publish_progress):
        self.calls += 1
        if self.calls <= self._fail_times:
            raise RetryableJobError("transient broker test failure")
        return await self._inner.run(job, publish_progress)


class _FailingPipeline:
    async def run(self, job, publish_progress):
        del job, publish_progress
        raise PermanentJobError("permanent broker test failure")


async def _wait_routing_key(queue, routing_key: str, timeout: float) -> bytes:
    deadline = asyncio.get_event_loop().time() + timeout
    while True:
        remaining = deadline - asyncio.get_event_loop().time()
        if remaining <= 0:
            raise TimeoutError(f"timed out waiting for {routing_key}")
        message = await asyncio.wait_for(
            queue.get(timeout=remaining), timeout=remaining
        )
        async with message.process():
            if message.routing_key == routing_key:
                return bytes(message.body)


@pytest.mark.asyncio
async def test_broker_success_publishes_completed(broker_url: str) -> None:
    settings = _isolated_settings(broker_url, max_retries=2)
    runtime = build_worker_runtime(settings, build_fake_exam_import_pipeline())
    await runtime.start()
    try:
        channel = runtime._connection.channel
        topology = await declare_topology(channel, settings)
        events = await channel.declare_queue(exclusive=True, auto_delete=True)
        await events.bind(topology.event_exchange, routing_key="#")

        command = _command()
        publisher = MessagePublisher(
            runtime._connection,
            settings.rabbitmq_command_exchange,
        )
        await publisher.publish(EXAM_IMPORT_REQUESTED_ROUTING_KEY, command)
        body = await _wait_routing_key(events, EXAM_IMPORT_COMPLETED_ROUTING_KEY, 15)
        completed = ExamImportCompleted.model_validate_json(body)
        assert completed.job_id == command.job_id
        assert completed.result.key
        assert completed.preview.key
    finally:
        await runtime.close()


@pytest.mark.asyncio
async def test_broker_transient_error_lands_on_retry_queue(broker_url: str) -> None:
    settings = _isolated_settings(broker_url, max_retries=1)
    flaky = _FlakyPipeline(build_fake_exam_import_pipeline(), fail_times=1)
    runtime = build_worker_runtime(settings, flaky)  # type: ignore[arg-type]
    await runtime.start()
    try:
        channel = runtime._connection.channel
        topology = await declare_topology(channel, settings)
        command = _command()
        publisher = MessagePublisher(
            runtime._connection,
            settings.rabbitmq_command_exchange,
        )
        await publisher.publish(EXAM_IMPORT_REQUESTED_ROUTING_KEY, command)

        retry_message = await asyncio.wait_for(
            topology.exam_import_retry_queue.get(timeout=5),
            timeout=5,
        )
        async with retry_message.process():
            assert retry_message.routing_key == EXAM_IMPORT_REQUESTED_ROUTING_KEY
            assert flaky.calls == 1
    finally:
        await runtime.close()


@pytest.mark.asyncio
async def test_broker_transient_error_retries_then_completes(broker_url: str) -> None:
    settings = _isolated_settings(broker_url, max_retries=1)
    flaky = _FlakyPipeline(build_fake_exam_import_pipeline(), fail_times=1)
    runtime = build_worker_runtime(settings, flaky)  # type: ignore[arg-type]
    await runtime.start()
    try:
        channel = runtime._connection.channel
        topology = await declare_topology(channel, settings)
        events = await channel.declare_queue(exclusive=True, auto_delete=True)
        await events.bind(topology.event_exchange, routing_key="#")

        command = _command()
        publisher = MessagePublisher(
            runtime._connection,
            settings.rabbitmq_command_exchange,
        )
        await publisher.publish(EXAM_IMPORT_REQUESTED_ROUTING_KEY, command)
        body = await _wait_routing_key(events, EXAM_IMPORT_COMPLETED_ROUTING_KEY, 20)
        completed = ExamImportCompleted.model_validate_json(body)
        assert completed.job_id == command.job_id
        assert flaky.calls >= 2
    finally:
        await runtime.close()


@pytest.mark.asyncio
async def test_broker_permanent_error_publishes_failed_and_dlq(broker_url: str) -> None:
    settings = _isolated_settings(broker_url, max_retries=0)
    runtime = build_worker_runtime(settings, _FailingPipeline())  # type: ignore[arg-type]
    await runtime.start()
    try:
        channel = runtime._connection.channel
        topology = await declare_topology(channel, settings)
        events = await channel.declare_queue(exclusive=True, auto_delete=True)
        await events.bind(topology.event_exchange, routing_key="#")

        command = _command()
        publisher = MessagePublisher(
            runtime._connection,
            settings.rabbitmq_command_exchange,
        )
        await publisher.publish(EXAM_IMPORT_REQUESTED_ROUTING_KEY, command)

        failed_body = await _wait_routing_key(
            events, EXAM_IMPORT_FAILED_ROUTING_KEY, 15
        )
        failed = ExamImportFailed.model_validate_json(failed_body)
        assert failed.job_id == command.job_id
        assert failed.error_code == "PermanentJobError"

        dead = await asyncio.wait_for(
            topology.dead_letter_queue.get(timeout=10),
            timeout=10,
        )
        async with dead.process():
            assert str(command.job_id).encode() in dead.body
    finally:
        await runtime.close()
