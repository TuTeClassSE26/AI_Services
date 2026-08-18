"""RabbitMQ robust connection and channel lifecycle."""

from aio_pika import connect_robust
from aio_pika.abc import AbstractRobustChannel, AbstractRobustConnection

from app.core.config import Settings


class RabbitMQConnection:
    """Own one reconnecting RabbitMQ connection and publisher-confirm channel."""

    def __init__(self, settings: Settings) -> None:
        self._url = settings.rabbitmq_url
        self._prefetch_count = settings.rabbitmq_prefetch_count
        self._connection: AbstractRobustConnection | None = None
        self._channel: AbstractRobustChannel | None = None

    @property
    def channel(self) -> AbstractRobustChannel:
        if self._channel is None or self._channel.is_closed:
            raise RuntimeError("RabbitMQ connection has not been opened")
        return self._channel

    async def connect(self) -> None:
        if self._connection is not None and not self._connection.is_closed:
            return

        self._connection = await connect_robust(self._url)
        self._channel = await self._connection.channel(
            publisher_confirms=True,
            on_return_raises=True,
        )
        await self._channel.set_qos(prefetch_count=self._prefetch_count)

    async def close(self) -> None:
        if self._channel is not None and not self._channel.is_closed:
            await self._channel.close()
        if self._connection is not None and not self._connection.is_closed:
            await self._connection.close()
        self._channel = None
        self._connection = None
