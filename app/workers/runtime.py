"""Reusable RabbitMQ worker runtime and handler registration."""

from app.core.config import Settings
from app.messaging.consumer import MessageConsumer
from app.messaging.publisher import MessagePublisher
from app.messaging.rabbitmq import RabbitMQConnection
from app.messaging.topology import declare_topology
from app.schemas.content_processing import (
    CONTENT_PROCESS_REQUESTED_ROUTING_KEY,
    ContentProcessRequested,
)
from app.schemas.essay_grading import (
    ESSAY_GRADING_REQUESTED_ROUTING_KEY,
    EssayGradingRequested,
)
from app.schemas.exam_imports import (
    EXAM_IMPORT_REQUESTED_ROUTING_KEY,
    ExamImportRequested,
)
from app.workers.handlers.content_process_handler import ContentProcessHandler
from app.workers.handlers.essay_grading_handler import EssayGradingHandler
from app.workers.handlers.exam_import_handler import ExamImportHandler


class WorkerRuntime:
    """Compose messaging infrastructure independently from AI stage adapters."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._connection = RabbitMQConnection(settings)
        self.event_publisher = MessagePublisher(
            self._connection,
            settings.rabbitmq_event_exchange,
            app_id=settings.app_name,
        )
        self._exam_consumer = MessageConsumer(
            self._connection,
            queue_name=settings.rabbitmq_exam_import_queue,
            retry_exchange_name=settings.rabbitmq_retry_exchange,
            max_retries=settings.rabbitmq_max_retries,
        )
        self._essay_consumer = MessageConsumer(
            self._connection,
            queue_name=settings.rabbitmq_essay_grading_queue,
            retry_exchange_name=settings.rabbitmq_retry_exchange,
            max_retries=settings.rabbitmq_max_retries,
        )
        self._content_consumer = MessageConsumer(
            self._connection,
            queue_name=settings.rabbitmq_content_process_queue,
            retry_exchange_name=settings.rabbitmq_retry_exchange,
            max_retries=settings.rabbitmq_max_retries,
        )
        self._started = False

    def register_exam_import_handler(self, handler: ExamImportHandler) -> None:
        """Register the exam import command handler."""
        self._exam_consumer.register_handler(
            EXAM_IMPORT_REQUESTED_ROUTING_KEY,
            ExamImportRequested,
            handler.handle,
            handler.handle_terminal_failure,
        )

    def register_essay_grading_handler(self, handler: EssayGradingHandler) -> None:
        """Register the essay grading and batch rubric generation command handlers."""
        for key in {
            ESSAY_GRADING_REQUESTED_ROUTING_KEY,
            "ai.essay-grading.requested",
            "ai.essay-grading.requested.v1",
        }:
            self._essay_consumer.register_handler(
                key,
                EssayGradingRequested,
                handler.handle,
                handler.handle_terminal_failure,
            )

        from app.schemas.essay_grading import (
            RUBRIC_BATCH_GENERATION_REQUESTED_ROUTING_KEY,
            BatchRubricGenerationRequested,
        )
        for key in {
            RUBRIC_BATCH_GENERATION_REQUESTED_ROUTING_KEY,
            "ai.rubric.generate.batch",
            "essay-grading-rubric-batch",
            "rubric.generate.batch",
        }:
            self._essay_consumer.register_handler(
                key,
                BatchRubricGenerationRequested,
                handler.handle_batch_rubric_generation,
                handler.handle_batch_terminal_failure,
            )

        from app.schemas.essay_grading import (
            SUBMISSION_GRADING_REQUESTED_ROUTING_KEY,
            SubmissionGradingRequested,
        )
        for key in {
            SUBMISSION_GRADING_REQUESTED_ROUTING_KEY,
            "submission.grading.requested.v1",
            "ai.submission-grading.requested",
            "submission-grading-batch",
        }:
            self._essay_consumer.register_handler(
                key,
                SubmissionGradingRequested,
                handler.handle_submission_batch,
                handler.handle_submission_batch_terminal_failure,
            )

    def register_content_process_handler(self, handler: ContentProcessHandler) -> None:
        """Register the content process command handler."""
        self._content_consumer.register_handler(
            CONTENT_PROCESS_REQUESTED_ROUTING_KEY,
            ContentProcessRequested,
            handler.handle,
            handler.handle_terminal_failure,
        )

    async def start(self) -> None:
        """Connect to RabbitMQ, declare topology, and start consumers."""
        await self._connection.connect()
        await declare_topology(self._connection.channel, self._settings)
        await self._exam_consumer.start()
        await self._essay_consumer.start()
        await self._content_consumer.start()
        self._started = True

    async def close(self) -> None:
        """Stop consumers and close RabbitMQ connection."""
        if self._started:
            await self._exam_consumer.stop()
            await self._essay_consumer.stop()
            await self._content_consumer.stop()
        await self._connection.close()
        self._started = False

