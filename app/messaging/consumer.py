"""Typed RabbitMQ consumer with bounded retry and dead-letter handling."""

import hashlib
import logging
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from aio_pika import DeliveryMode, Message
from aio_pika.abc import AbstractExchange, AbstractIncomingMessage, AbstractQueue
from pydantic import ValidationError

from app.core import usage_meter
from app.core.exceptions import JobValidationError, PermanentJobError
from app.messaging.rabbitmq import RabbitMQConnection
from app.schemas.jobs import JobMessageEnvelope

logger = logging.getLogger(__name__)

TJobMessage = TypeVar("TJobMessage", bound=JobMessageEnvelope)

JobHandler = Callable[[Any], Awaitable[None]]
FailureHandler = Callable[[Any, Exception], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class HandlerRegistration:
    """Validated message model and callbacks associated with one routing key."""

    message_model: type[JobMessageEnvelope]
    handler: JobHandler
    failure_handler: FailureHandler | None = None


class MessageConsumer:
    """Deserialize by route and ACK only after successful processing."""

    def __init__(
        self,
        connection: RabbitMQConnection,
        queue_name: str,
        retry_exchange_name: str,
        max_retries: int,
    ) -> None:
        self._connection = connection
        self._queue_name = queue_name
        self._retry_exchange_name = retry_exchange_name
        self._max_retries = max_retries
        self._handlers: dict[str, HandlerRegistration] = {}
        self._queue: AbstractQueue | None = None
        self._retry_exchange: AbstractExchange | None = None
        self._consumer_tag: str | None = None
        self._completed_deliveries: OrderedDict[str, float] = OrderedDict()

    def register_handler(
        self,
        routing_key: str,
        message_model: type[TJobMessage],
        handler: Callable[[TJobMessage], Awaitable[None]],
        failure_handler: (
            Callable[[TJobMessage, Exception], Awaitable[None]] | None
        ) = None,
    ) -> None:
        """Register the typed job handler and terminal failure callback."""
        if routing_key in self._handlers:
            raise ValueError(f"handler already registered for {routing_key}")
        self._handlers[routing_key] = HandlerRegistration(
            message_model=message_model,
            handler=handler,
            failure_handler=failure_handler,
        )

    async def start(self) -> None:
        """Declare the queue and start consuming registered jobs."""
        channel = self._connection.channel
        self._queue = await channel.get_queue(self._queue_name)
        self._retry_exchange = await channel.get_exchange(self._retry_exchange_name)
        self._consumer_tag = await self._queue.consume(
            self._handle_message,
            no_ack=False,
        )
        logger.info("RabbitMQ consumer started queue=%s", self._queue_name)

    async def stop(self) -> None:
        """Stop consuming jobs and release the consumer registration."""
        if self._queue is not None and self._consumer_tag is not None:
            await self._queue.cancel(self._consumer_tag)
        self._consumer_tag = None

    async def _handle_message(self, message: AbstractIncomingMessage) -> None:
        routing_key = message.routing_key or ""
        registration = self._handlers.get(routing_key)
        if registration is None:
            logger.error("No handler registered routing_key=%s", routing_key)
            await message.reject(requeue=False)
            return

        try:
            job = registration.message_model.model_validate_json(message.body)
        except ValidationError as error:
            logger.error(
                "Invalid RabbitMQ payload routing_key=%s error=%s",
                routing_key,
                error,
            )
            await message.reject(requeue=False)
            return

        # Compare the complete command bytes, not job ID alone: changed input must run.
        delivery_key = hashlib.sha256(
            routing_key.encode() + b"\0" + message.body
        ).hexdigest()
        now = time.monotonic()
        while self._completed_deliveries:
            oldest_key, completed_at = next(iter(self._completed_deliveries.items()))
            if now - completed_at < 1800:
                break
            self._completed_deliveries.pop(oldest_key)
        if delivery_key in self._completed_deliveries:
            await message.ack()
            logger.info(
                "Duplicate completed delivery acknowledged job_id=%s message_id=%s routing_key=%s",
                job.job_id,
                message.message_id,
                routing_key,
            )
            return

        # Usage of earlier attempts rides on the retry headers, so the job is billed for all of them.
        meter = usage_meter.UsageMeter.from_headers(
            message.headers,
            job_id=str(job.job_id),
            request_id=message.message_id,
        )
        # Retries keep the message id, so every attempt lands in the same log group.
        meter.run_id = message.message_id or str(job.job_id)
        meter.trigger = routing_key
        with usage_meter.metering(meter):
            await self._run_job(message, registration, job, routing_key, delivery_key)

    async def _run_job(
        self,
        message: AbstractIncomingMessage,
        registration: HandlerRegistration,
        job: JobMessageEnvelope,
        routing_key: str,
        delivery_key: str,
    ) -> None:
        try:
            logger.info(
                "Processing delivery job_id=%s message_id=%s routing_key=%s retry_count=%s redelivered=%s",
                job.job_id,
                message.message_id,
                routing_key,
                self._retry_count(message),
                getattr(message, "redelivered", False),
            )
            await registration.handler(job)
        except (JobValidationError, PermanentJobError) as error:
            await self._terminal_failure(registration, job, error)
            await message.reject(requeue=False)
        except Exception as error:
            retry_count = self._retry_count(message)
            if retry_count < self._max_retries:
                await self._publish_retry(message, retry_count + 1)
                await message.ack()
                logger.warning(
                    "Job scheduled for retry job_id=%s attempt=%s error=%s",
                    job.job_id,
                    retry_count + 1,
                    error,
                )
            else:
                await self._terminal_failure(registration, job, error)
                await message.reject(requeue=False)
        else:
            await message.ack()
            self._completed_deliveries[delivery_key] = time.monotonic()
            if len(self._completed_deliveries) > 1024:
                self._completed_deliveries.popitem(last=False)
            logger.info(
                "Job completed job_id=%s routing_key=%s", job.job_id, routing_key
            )

    async def _publish_retry(
        self,
        incoming: AbstractIncomingMessage,
        retry_count: int,
    ) -> None:
        if self._retry_exchange is None:
            raise RuntimeError("RabbitMQ consumer has not been started")

        headers = usage_meter.strip_usage_headers(incoming.headers)
        headers["x-retry-count"] = retry_count
        meter = usage_meter.current_meter()
        if meter is not None:
            headers.update(meter.to_headers())
        await self._retry_exchange.publish(
            Message(
                body=incoming.body,
                content_type=incoming.content_type or "application/json",
                content_encoding=incoming.content_encoding or "utf-8",
                delivery_mode=DeliveryMode.PERSISTENT,
                message_id=incoming.message_id,
                correlation_id=incoming.correlation_id,
                type=incoming.type,
                app_id=incoming.app_id,
                headers=headers,
            ),
            routing_key=incoming.routing_key or "",
            mandatory=True,
        )

    @staticmethod
    def _retry_count(message: AbstractIncomingMessage) -> int:
        raw_count = (message.headers or {}).get("x-retry-count", 0)
        if isinstance(raw_count, (int, float, str)):
            try:
                return max(0, int(raw_count))
            except (TypeError, ValueError):
                return 0
        return 0

    @staticmethod
    async def _terminal_failure(
        registration: HandlerRegistration,
        job: JobMessageEnvelope,
        error: Exception,
    ) -> None:
        logger.error(
            "Job permanently failed job_id=%s error=%s",
            job.job_id,
            error,
        )
        if registration.failure_handler is not None:
            try:
                await registration.failure_handler(job, error)
            except Exception:
                logger.exception(
                    "Failed to publish terminal job failure job_id=%s", job.job_id
                )
