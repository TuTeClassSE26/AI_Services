"""RabbitMQ handler for content-processing jobs."""

from app.messaging.publisher import MessagePublisher
from app.pipelines.content_processing_pipeline import ContentProcessingPipeline
from app.schemas.content_processing import (
    CONTENT_PROCESS_COMPLETED_ROUTING_KEY,
    CONTENT_PROCESS_FAILED_ROUTING_KEY,
    ContentProcessCompleted,
    ContentProcessFailed,
    ContentProcessRequested,
)
from app.schemas.jobs import BaseJobMessage


class ContentProcessHandler:
    """Run the content-processing pipeline and publish completed/failed events."""

    def __init__(
        self,
        pipeline: ContentProcessingPipeline,
        event_publisher: MessagePublisher,
    ) -> None:
        self._pipeline = pipeline
        self._event_publisher = event_publisher

    async def handle(self, job: ContentProcessRequested) -> None:
        """Process ``job`` and publish ``content.process.completed.v1``."""
        outcome = await self._pipeline.run(job)
        await self._event_publisher.publish(
            CONTENT_PROCESS_COMPLETED_ROUTING_KEY,
            ContentProcessCompleted(
                job_id=job.job_id,
                correlation_id=job.correlation_id,
                assignment_id=job.assignment_id,
                question_id=job.question_id,
                attempt_id=job.attempt_id,
                processed=outcome.processed_ref,
                attachment_summaries=list(outcome.attachment_summaries),
            ),
        )

    async def handle_terminal_failure(
        self,
        job: BaseJobMessage,
        error: Exception,
    ) -> None:
        """Publish ``content.process.failed.v1`` after retries are exhausted."""
        if not isinstance(job, ContentProcessRequested):
            return
        await self._event_publisher.publish(
            CONTENT_PROCESS_FAILED_ROUTING_KEY,
            ContentProcessFailed(
                job_id=job.job_id,
                correlation_id=job.correlation_id,
                assignment_id=job.assignment_id,
                question_id=job.question_id,
                attempt_id=job.attempt_id,
                error_code=type(error).__name__,
                error_message=str(error) or "Content processing failed",
            ),
        )
