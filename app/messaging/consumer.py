"""RabbitMQ consumer and handler resolution skeleton."""

from collections.abc import Awaitable, Callable

from app.messaging.rabbitmq import RabbitMQConnection
from app.schemas.jobs import BaseJobMessage

JobHandler = Callable[[BaseJobMessage], Awaitable[None]]


class MessageConsumer:
    """Validate incoming messages, resolve handlers, and manage acknowledgements."""

    def __init__(self, connection: RabbitMQConnection) -> None:
        self._connection = connection
        self._handlers: dict[str, JobHandler] = {}

    def register_handler(self, routing_key: str, handler: JobHandler) -> None:
        """Register one handler for a routing key."""
        self._handlers[routing_key] = handler

    async def start(self) -> None:
        """Start consuming in a future implementation milestone."""
        raise NotImplementedError("RabbitMQ consumption is not implemented")
