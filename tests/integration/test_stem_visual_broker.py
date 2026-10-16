"""Optional local RabbitMQ v2 wire delivery and idempotent terminal resend test."""

import asyncio
import os
import subprocess
from uuid import uuid4

import pytest
from aio_pika import ExchangeType, Message
from app.core.config import Settings
from app.messaging.consumer import MessageConsumer
from app.messaging.publisher import MessagePublisher
from app.messaging.rabbitmq import RabbitMQConnection
from app.schemas.stem_visual import (
    VISUAL_GENERATE_COMPLETED_ROUTING_KEY,
    VISUAL_GENERATE_REQUESTED_ROUTING_KEY,
    VisualGenerationRequested,
)
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.production import ProductionVisualExecutor
from app.services.stem_visual.shared_store import SharedVisualStore
from app.workers.handlers.visual_generation_handler import VisualGenerationHandler

from tests.unit.services.stem_visual.test_production_contract import (
    FixtureRenderer,
    MemoryStorage,
    request,
)


@pytest.mark.requires_broker
@pytest.mark.asyncio
async def test_local_broker_v2_delivery_and_exact_replay():
    image = os.environ.get("STEM_TEST_RABBIT_IMAGE")
    if not image:
        pytest.skip(
            "Set STEM_TEST_RABBIT_IMAGE to an immutable local RabbitMQ image ID"
        )
    name = "stem-rabbit-test-" + uuid4().hex
    connection = consumer = None
    try:
        subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                name,
                "--memory=512m",
                "-p",
                "127.0.0.1::5672",
                image,
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
        host_port = (
            subprocess.check_output(["docker", "port", name, "5672/tcp"], text=True)
            .strip()
            .rsplit(":", 1)[1]
        )
        connection = RabbitMQConnection(
            Settings(
                rabbitmq_url=f"amqp://guest:guest@127.0.0.1:{host_port}/",
                rabbitmq_prefetch_count=1,
            )
        )
        for _ in range(30):
            try:
                await connection.connect()
                break
            except Exception:
                await asyncio.sleep(0.5)
        else:
            pytest.fail("Disposable RabbitMQ did not become ready")
        channel = connection.channel
        key = uuid4().hex
        commands = await channel.declare_exchange(
            "stem.commands." + key, ExchangeType.TOPIC
        )
        events = await channel.declare_exchange(
            "stem.events." + key, ExchangeType.TOPIC
        )
        await channel.declare_exchange("stem.retry." + key, ExchangeType.TOPIC)
        request_queue = await channel.declare_queue("stem.request." + key, durable=True)
        await request_queue.bind(
            commands, routing_key=VISUAL_GENERATE_REQUESTED_ROUTING_KEY
        )
        result_queue = await channel.declare_queue("stem.result." + key, durable=True)
        await result_queue.bind(
            events, routing_key=VISUAL_GENERATE_COMPLETED_ROUTING_KEY
        )
        shared = SharedVisualStore(MemoryStorage())
        job = await request(shared)
        handler = VisualGenerationHandler(
            StemVisualPipeline(),
            MessagePublisher(connection, events.name),
            v2_executor=ProductionVisualExecutor(shared, FixtureRenderer()),
        )
        consumer = MessageConsumer(
            connection, request_queue.name, "stem.retry." + key, 0
        )
        consumer.register_handler(
            VISUAL_GENERATE_REQUESTED_ROUTING_KEY,
            VisualGenerationRequested,
            handler.handle,
        )
        await consumer.start()

        async def send_and_receive(command):
            await commands.publish(
                Message(
                    body=command.model_dump_json(by_alias=True).encode(),
                    content_type="application/json",
                ),
                routing_key=VISUAL_GENERATE_REQUESTED_ROUTING_KEY,
            )
            for _ in range(200):
                message = await result_queue.get(timeout=1, fail=False)
                if message is not None:
                    await message.ack()
                    return message.body
                await asyncio.sleep(0.1)
            pytest.fail("No terminal visual event arrived")

        first = await send_and_receive(job)
        second = await send_and_receive(job.model_copy(update={"message_id": uuid4()}))
        assert first == second
        assert len(shared.storage.objects) > 5
    finally:
        if consumer is not None:
            await consumer.stop()
        if connection is not None:
            await connection.close()
        subprocess.run(
            ["docker", "rm", "-f", name], capture_output=True, timeout=15, check=False
        )
