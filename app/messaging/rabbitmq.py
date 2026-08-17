"""RabbitMQ connection lifecycle skeleton."""

from app.core.config import Settings


class RabbitMQConnection:
    """Own the RabbitMQ connection lifecycle for a runtime."""

    def __init__(self, settings: Settings) -> None:
        self._url = settings.rabbitmq_url

    async def connect(self) -> None:
        raise NotImplementedError("RabbitMQ connection is not implemented")

    async def close(self) -> None:
        raise NotImplementedError("RabbitMQ connection is not implemented")
