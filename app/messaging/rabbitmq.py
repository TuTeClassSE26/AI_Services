"""RabbitMQ robust connection and channel lifecycle."""

from aio_pika import connect_robust
from aio_pika.abc import AbstractChannel, AbstractRobustConnection

from app.core.config import Settings


class RabbitMQConnection:
    """Own one reconnecting RabbitMQ connection and publisher-confirm channel."""

    def __init__(self, settings: Settings) -> None:
        self._url = settings.rabbitmq_url
        self._prefetch_count = settings.rabbitmq_prefetch_count
        self._connection: AbstractRobustConnection | None = None
        self._channel: AbstractChannel | None = None

    @property
    def channel(self) -> AbstractChannel:
        """Return the open publisher channel; raise if connection is unavailable."""
        if self._channel is None or self._channel.is_closed:
            raise RuntimeError("RabbitMQ connection has not been opened")
        return self._channel

    async def connect(self) -> None:
        """Open a reconnecting connection and configure consumer prefetch."""
        if self._connection is not None and not self._connection.is_closed:
            return

        self._connection = await connect_robust(self._url)
        channel = await self._connection.channel(
            publisher_confirms=True,
            on_return_raises=True,
        )
        await channel.set_qos(prefetch_count=self._prefetch_count)
        self._channel = channel

    async def close(self) -> None:
        """Close owned channel and connection, then clear their references."""
        if self._channel is not None and not self._channel.is_closed:
            await self._channel.close()
        if self._connection is not None and not self._connection.is_closed:
            await self._connection.close()
        self._channel = None
        self._connection = None
