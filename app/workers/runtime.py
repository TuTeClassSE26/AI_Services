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
from app.schemas.exam_imports import (
    EXAM_IMPORT_REQUESTED_ROUTING_KEY,
    ExamImportRequested,
)
from app.schemas.document_previews import (
    DOCUMENT_PREVIEW_REQUESTED_ROUTING_KEY,
    DocumentPreviewRequested,
)
from app.schemas.question_edits import (
    QUESTION_EDIT_REQUESTED_ROUTING_KEY,
    QuestionEditRequested,
)
from app.workers.handlers.content_process_handler import ContentProcessHandler
from app.workers.handlers.document_preview_handler import DocumentPreviewHandler
from app.workers.handlers.exam_import_handler import ExamImportHandler
from app.workers.handlers.question_edit_handler import QuestionEditHandler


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
        self._consumer = MessageConsumer(
            self._connection,
            queue_name=settings.rabbitmq_exam_import_queue,
            retry_exchange_name=settings.rabbitmq_retry_exchange,
            max_retries=settings.rabbitmq_max_retries,
        )
        self._content_consumer = MessageConsumer(
            self._connection,
            queue_name=settings.rabbitmq_content_process_queue,
            retry_exchange_name=settings.rabbitmq_retry_exchange,
            max_retries=settings.rabbitmq_max_retries,
        )
        self._question_edit_consumer = MessageConsumer(
            self._connection,
            queue_name=settings.rabbitmq_question_edit_queue,
            retry_exchange_name=settings.rabbitmq_retry_exchange,
            max_retries=settings.rabbitmq_max_retries,
        )
        self._document_preview_consumer = MessageConsumer(
            self._connection,
            queue_name=settings.rabbitmq_document_preview_queue,
            retry_exchange_name=settings.rabbitmq_retry_exchange,
            max_retries=settings.rabbitmq_max_retries,
        )
        self._started = False

    def register_exam_import_handler(self, handler: ExamImportHandler) -> None:
        self._consumer.register_handler(
            EXAM_IMPORT_REQUESTED_ROUTING_KEY,
            ExamImportRequested,
            handler.handle,
            handler.handle_terminal_failure,
        )

    def register_content_process_handler(self, handler: ContentProcessHandler) -> None:
        self._content_consumer.register_handler(
            CONTENT_PROCESS_REQUESTED_ROUTING_KEY,
            ContentProcessRequested,
            handler.handle,
            handler.handle_terminal_failure,
        )

    def register_question_edit_handler(self, handler: QuestionEditHandler) -> None:
        self._question_edit_consumer.register_handler(
            QUESTION_EDIT_REQUESTED_ROUTING_KEY,
            QuestionEditRequested,
            handler.handle,
            handler.handle_terminal_failure,
        )

    def register_document_preview_handler(self, handler: DocumentPreviewHandler) -> None:
        self._document_preview_consumer.register_handler(
            DOCUMENT_PREVIEW_REQUESTED_ROUTING_KEY,
            DocumentPreviewRequested,
            handler.handle,
            handler.handle_terminal_failure,
        )

    async def start(self) -> None:
        await self._connection.connect()
        await declare_topology(self._connection.channel, self._settings)
        await self._consumer.start()
        await self._content_consumer.start()
        await self._question_edit_consumer.start()
        await self._document_preview_consumer.start()
        self._started = True

    async def close(self) -> None:
        if self._started:
            await self._consumer.stop()
            await self._content_consumer.stop()
            await self._question_edit_consumer.stop()
            await self._document_preview_consumer.stop()
        await self._connection.close()
        self._started = False
