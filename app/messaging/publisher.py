"""Validated JSON publisher with persistent messages and confirms."""

from datetime import UTC, datetime

from aio_pika import DeliveryMode, Message
from pydantic import BaseModel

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
        channel = self._connection.channel
        exchange = await channel.get_exchange(self._exchange_name)
        payload = message.model_dump_json(by_alias=True).encode("utf-8")
        schema_version = getattr(message, "schema_version", 1)
        message_id = getattr(message, "message_id", None) or getattr(
            message,
            "event_id",
            None,
        )
        correlation_id = getattr(message, "correlation_id", None)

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
                headers={"schema-version": schema_version},
            ),
            routing_key=routing_key,
            mandatory=False,
        )
