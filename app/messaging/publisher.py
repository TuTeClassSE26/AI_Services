"""Validated JSON publisher with persistent messages and confirms."""

from datetime import UTC, datetime

from aio_pika import DeliveryMode, Message
from pydantic import BaseModel

from app.core import usage_meter
from app.messaging.rabbitmq import RabbitMQConnection


class MessagePublisher:
    """Publish Pydantic messages to one configured topic exchange."""

    def __init__(
        self,
        connection: RabbitMQConnection,
        exchange_name: str,
        app_id: str = "tuteclass-ai-services",
    ) -> None:
        self._connection = connection
        self._exchange_name = exchange_name
        self._app_id = app_id

    async def publish(self, routing_key: str, message: BaseModel) -> None:
        """Serialize the event contract and publish it to RabbitMQ."""
        channel = self._connection.channel
        exchange = await channel.get_exchange(self._exchange_name)
        # Receiver DTOs differ by event family; keep all other contracts camelCase.
        snake_case_events = {
            "submission.grading.completed.v1",
            "submission.grading.failed.v1",
            "rubric.generate.batch.failed",
        }
        payload = message.model_dump_json(
            by_alias=routing_key not in snake_case_events
        ).encode("utf-8")
        schema_version = getattr(message, "schema_version", 1)
        message_id = getattr(message, "message_id", None) or getattr(
            message,
            "event_id",
            None,
        )
        correlation_id = getattr(message, "correlation_id", None)
        headers: dict[str, object] = {"schema-version": schema_version}
        meter = usage_meter.current_meter()
        if meter is not None:
            # Running totals; the backend settles credits from its terminal events.
            headers.update(meter.to_headers())

        await exchange.publish(
            Message(
                body=payload,
                content_type="application/json",
                content_encoding="utf-8",
                delivery_mode=DeliveryMode.PERSISTENT,
                message_id=str(message_id) if message_id is not None else None,
                correlation_id=(
                    str(correlation_id) if correlation_id is not None else None
                ),
                timestamp=datetime.now(UTC),
                type=type(message).__name__,
                app_id=self._app_id,
                headers=headers,
            ),
            routing_key=routing_key,
            mandatory=False,
        )
