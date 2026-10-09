"""RabbitMQ handler for the exam import pipeline."""

from app.messaging.publisher import MessagePublisher
from app.pipelines.exam_import_pipeline import ExamImportPipeline
from app.schemas.exam_imports import (
    EXAM_IMPORT_COMPLETED_ROUTING_KEY,
    EXAM_IMPORT_FAILED_ROUTING_KEY,
    EXAM_IMPORT_PROGRESS_ROUTING_KEY,
    ExamImportCompleted,
    ExamImportFailed,
    ExamImportProgressed,
    ExamImportRequested,
    ExamImportStage,
)


class ExamImportHandler:
    """Run imports and publish progress, completion, or terminal failure events."""

    def __init__(
        self,
        pipeline: ExamImportPipeline,
        event_publisher: MessagePublisher,
    ) -> None:
        self._pipeline = pipeline
        self._event_publisher = event_publisher

    async def handle(self, job: ExamImportRequested) -> None:
        """Run the injected pipeline; propagate failures to the consumer."""

        async def publish_progress(stage: ExamImportStage, percent: int) -> None:
            await self._event_publisher.publish(
                EXAM_IMPORT_PROGRESS_ROUTING_KEY,
                ExamImportProgressed(
                    job_id=job.job_id,
                    correlation_id=job.correlation_id,
                    document_id=job.document_id,
                    stage=stage,
                    progress_percent=percent,
                ),
            )

        outcome = await self._pipeline.run(job, publish_progress)
        await self._event_publisher.publish(
            EXAM_IMPORT_COMPLETED_ROUTING_KEY,
            ExamImportCompleted(
                job_id=job.job_id,
                correlation_id=job.correlation_id,
                document_id=job.document_id,
                result=outcome.artifacts.result,
                preview=outcome.artifacts.preview,
                issue_summary=outcome.issue_summary,
            ),
        )

    async def handle_terminal_failure(
        self,
        job: ExamImportRequested,
        error: Exception,
    ) -> None:
        """Publish the terminal failed event after retries are exhausted."""
        await self._event_publisher.publish(
            EXAM_IMPORT_FAILED_ROUTING_KEY,
            ExamImportFailed(
                job_id=job.job_id,
                correlation_id=job.correlation_id,
                document_id=job.document_id,
                error_code=type(error).__name__,
                error_message=str(error) or "Exam import failed",
            ),
        )
