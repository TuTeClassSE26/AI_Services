"""Reusable RabbitMQ worker runtime and handler registration."""

from app.core.config import Settings
from app.messaging.consumer import MessageConsumer
from app.messaging.publisher import MessagePublisher
from app.messaging.rabbitmq import RabbitMQConnection
from app.messaging.topology import declare_topology
from app.schemas.assignment_generation import (
    ASSIGNMENT_GENERATION_REQUESTED_ROUTING_KEY,
    AssignmentGenerationRequested,
)
from app.schemas.content_processing import (
    CONTENT_PROCESS_REQUESTED_ROUTING_KEY,
    ContentProcessRequested,
)
from app.schemas.document_previews import (
    DOCUMENT_PREVIEW_REQUESTED_ROUTING_KEY,
    DocumentPreviewRequested,
)
from app.schemas.essay_grading import (
    ESSAY_GRADING_REQUESTED_ROUTING_KEY,
    EssayGradingRequested,
    SubmissionGradingRequested,
)
from app.schemas.exam_imports import (
    EXAM_IMPORT_REQUESTED_ROUTING_KEY,
    ExamImportRequested,
)
from app.schemas.question_edits import (
    QUESTION_EDIT_REQUESTED_ROUTING_KEY,
    QuestionEditRequested,
)
from app.schemas.stem_visual import (
    VISUAL_GENERATE_REQUESTED_ROUTING_KEY,
    VisualGenerationRequested,
)
from app.workers.handlers.assignment_generation_handler import (
    AssignmentGenerationHandler,
)
from app.workers.handlers.content_process_handler import ContentProcessHandler
from app.workers.handlers.document_preview_handler import DocumentPreviewHandler
from app.workers.handlers.essay_grading_handler import EssayGradingHandler
from app.workers.handlers.exam_import_handler import ExamImportHandler
from app.workers.handlers.question_edit_handler import QuestionEditHandler
from app.workers.handlers.visual_generation_handler import VisualGenerationHandler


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
        self._assignment_generation_consumer = MessageConsumer(
            self._connection,
            queue_name=settings.rabbitmq_assignment_generation_queue,
            retry_exchange_name=settings.rabbitmq_retry_exchange,
            max_retries=settings.rabbitmq_max_retries,
        )
        self._visual_generate_consumer = MessageConsumer(
            self._connection,
            queue_name=settings.rabbitmq_visual_generate_queue,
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
        )

        for key in {
            ESSAY_GRADING_REQUESTED_ROUTING_KEY,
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

    def register_question_edit_handler(self, handler: QuestionEditHandler) -> None:
        """Register the question edit command handler."""
        self._question_edit_consumer.register_handler(
            QUESTION_EDIT_REQUESTED_ROUTING_KEY,
            QuestionEditRequested,
            handler.handle,
            handler.handle_terminal_failure,
        )

    def register_document_preview_handler(
        self, handler: DocumentPreviewHandler
    ) -> None:
        """Register the document preview command handler."""
        self._document_preview_consumer.register_handler(
            DOCUMENT_PREVIEW_REQUESTED_ROUTING_KEY,
            DocumentPreviewRequested,
            handler.handle,
            handler.handle_terminal_failure,
        )

    def register_assignment_generation_handler(
        self,
        handler: AssignmentGenerationHandler,
    ) -> None:
        """Register the assignment generation command handler."""
        self._assignment_generation_consumer.register_handler(
            ASSIGNMENT_GENERATION_REQUESTED_ROUTING_KEY,
            AssignmentGenerationRequested,
            handler.handle,
            handler.handle_terminal_failure,
        )

    def register_visual_generation_handler(
        self,
        handler: VisualGenerationHandler,
    ) -> None:
        """Register the STEM visual generation command handler."""
        self._visual_generate_consumer.register_handler(
            VISUAL_GENERATE_REQUESTED_ROUTING_KEY,
            VisualGenerationRequested,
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
        await self._question_edit_consumer.start()
        await self._document_preview_consumer.start()
        await self._assignment_generation_consumer.start()
        await self._visual_generate_consumer.start()
        self._started = True

    async def close(self) -> None:
        """Stop consumers and close RabbitMQ connection."""
        if self._started:
            await self._exam_consumer.stop()
            await self._essay_consumer.stop()
            await self._content_consumer.stop()
            await self._question_edit_consumer.stop()
            await self._document_preview_consumer.stop()
            await self._assignment_generation_consumer.stop()
            await self._visual_generate_consumer.stop()
        await self._connection.close()
        self._started = False
