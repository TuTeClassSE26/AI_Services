"""RabbitMQ message publisher skeleton."""

from pydantic import BaseModel

from app.messaging.rabbitmq import RabbitMQConnection


class MessagePublisher:
    """Serialize and publish validated Pydantic messages."""

    def __init__(self, connection: RabbitMQConnection) -> None:
        self._connection = connection

    async def publish(self, routing_key: str, message: BaseModel) -> None:
        del routing_key, message
        raise NotImplementedError("RabbitMQ publishing is not implemented")
