"""Durable RabbitMQ topology owned by AI Services."""

from dataclasses import dataclass

from aio_pika import ExchangeType
from aio_pika.abc import (
    AbstractRobustChannel,
    AbstractRobustExchange,
    AbstractRobustQueue,
)

from app.core.config import Settings
from app.schemas.content_processing import CONTENT_PROCESS_REQUESTED_ROUTING_KEY
from app.schemas.essay_grading import (
    ESSAY_GRADING_REQUESTED_ROUTING_KEY,
    RUBRIC_BATCH_GENERATION_REQUESTED_ROUTING_KEY,
)
from app.schemas.exam_imports import EXAM_IMPORT_REQUESTED_ROUTING_KEY


@dataclass(frozen=True, slots=True)
class DeclaredTopology:
    command_exchange: AbstractRobustExchange
    event_exchange: AbstractRobustExchange
    retry_exchange: AbstractRobustExchange
    dead_letter_exchange: AbstractRobustExchange
    exam_import_queue: AbstractRobustQueue
    exam_import_retry_queue: AbstractRobustQueue
    content_process_queue: AbstractRobustQueue
    content_process_retry_queue: AbstractRobustQueue
    essay_grading_queue: AbstractRobustQueue
    essay_grading_retry_queue: AbstractRobustQueue
    dead_letter_queue: AbstractRobustQueue


async def declare_topology(
    channel: AbstractRobustChannel,
    settings: Settings,
) -> DeclaredTopology:
    """Declare exchanges, bindings, retry delay queue, and dead-letter queue."""

    command_exchange = await channel.declare_exchange(
        settings.rabbitmq_command_exchange,
        ExchangeType.TOPIC,
        durable=True,
    )
    event_exchange = await channel.declare_exchange(
        settings.rabbitmq_event_exchange,
        ExchangeType.TOPIC,
        durable=True,
    )
    retry_exchange = await channel.declare_exchange(
        settings.rabbitmq_retry_exchange,
        ExchangeType.TOPIC,
        durable=True,
    )
    dead_letter_exchange = await channel.declare_exchange(
        settings.rabbitmq_dead_letter_exchange,
        ExchangeType.TOPIC,
        durable=True,
    )

    exam_import_queue = await channel.declare_queue(
        settings.rabbitmq_exam_import_queue,
        durable=True,
        arguments={
            "x-dead-letter-exchange": settings.rabbitmq_dead_letter_exchange,
        },
    )
    await exam_import_queue.bind(
        command_exchange,
        routing_key=EXAM_IMPORT_REQUESTED_ROUTING_KEY,
    )

    exam_import_retry_queue = await channel.declare_queue(
        settings.rabbitmq_exam_import_retry_queue,
        durable=True,
        arguments={
            "x-message-ttl": settings.rabbitmq_retry_delay_ms,
            "x-dead-letter-exchange": settings.rabbitmq_command_exchange,
        },
    )
    await exam_import_retry_queue.bind(
        retry_exchange,
        routing_key=EXAM_IMPORT_REQUESTED_ROUTING_KEY,
    )

    content_process_queue = await channel.declare_queue(
        settings.rabbitmq_content_process_queue,
        durable=True,
        arguments={
            "x-dead-letter-exchange": settings.rabbitmq_dead_letter_exchange,
        },
    )
    await content_process_queue.bind(
        command_exchange,
        routing_key=CONTENT_PROCESS_REQUESTED_ROUTING_KEY,
    )

    content_process_retry_queue = await channel.declare_queue(
        settings.rabbitmq_content_process_retry_queue,
        durable=True,
        arguments={
            "x-message-ttl": settings.rabbitmq_retry_delay_ms,
            "x-dead-letter-exchange": settings.rabbitmq_command_exchange,
        },
    )
    await content_process_retry_queue.bind(
        retry_exchange,
        routing_key=CONTENT_PROCESS_REQUESTED_ROUTING_KEY,
    )

    dead_letter_queue = await channel.declare_queue(
        settings.rabbitmq_dead_letter_queue,
        durable=True,
    )
    await dead_letter_queue.bind(dead_letter_exchange, routing_key="#")

    # Essay Grading Queue & Retry
    essay_grading_queue = await channel.declare_queue(
        settings.rabbitmq_essay_grading_queue,
        durable=True,
        arguments={
            "x-dead-letter-exchange": settings.rabbitmq_dead_letter_exchange,
        },
    )
    essay_grading_keys = (
        ESSAY_GRADING_REQUESTED_ROUTING_KEY,
        "ai.essay-grading.requested",
        "ai.essay-grading.requested.v1",
        RUBRIC_BATCH_GENERATION_REQUESTED_ROUTING_KEY,
        "ai.rubric.generate.batch",
        "essay-grading-rubric-batch",
        "submission.grading.requested.v1",
        "ai.submission-grading.requested",
        "submission-grading-batch",
    )
    # Remove legacy broad bindings retained by durable queues across upgrades.
    # Worker commands must not receive grading completion/failure events.
    await essay_grading_queue.unbind(command_exchange, routing_key="essay.grading.#")
    await essay_grading_queue.unbind(event_exchange, routing_key="essay.grading.#")
    for key in essay_grading_keys:
        await essay_grading_queue.bind(
            command_exchange,
            routing_key=key,
        )

    essay_grading_retry_queue = await channel.declare_queue(
        settings.rabbitmq_essay_grading_retry_queue,
        durable=True,
        arguments={
            "x-message-ttl": settings.rabbitmq_retry_delay_ms,
            "x-dead-letter-exchange": settings.rabbitmq_command_exchange,
        },
    )
    for key in essay_grading_keys:
        await essay_grading_retry_queue.bind(
            retry_exchange,
            routing_key=key,
        )

    return DeclaredTopology(
        command_exchange=command_exchange,
        event_exchange=event_exchange,
        retry_exchange=retry_exchange,
        dead_letter_exchange=dead_letter_exchange,
        exam_import_queue=exam_import_queue,
        exam_import_retry_queue=exam_import_retry_queue,
        content_process_queue=content_process_queue,
        content_process_retry_queue=content_process_retry_queue,
        essay_grading_queue=essay_grading_queue,
        essay_grading_retry_queue=essay_grading_retry_queue,
        dead_letter_queue=dead_letter_queue,
    )
