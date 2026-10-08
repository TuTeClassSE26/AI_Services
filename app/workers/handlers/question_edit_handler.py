"""RabbitMQ handler for one-question AI edits."""

from app.messaging.publisher import MessagePublisher
from app.schemas.jobs import BaseJobMessage
from app.schemas.question_edits import (
    QUESTION_EDIT_COMPLETED_ROUTING_KEY,
    QUESTION_EDIT_FAILED_ROUTING_KEY,
    QuestionEditCompleted,
    QuestionEditFailed,
    QuestionEditRequested,
)
from app.services.exam_import.question_editor import QuestionEditor


class QuestionEditHandler:
    """Run ``QuestionEditor`` and publish completed/failed events."""

    def __init__(
        self,
        editor: QuestionEditor,
        event_publisher: MessagePublisher,
    ) -> None:
        self._editor = editor
        self._event_publisher = event_publisher

    async def handle(self, job: QuestionEditRequested) -> None:
        """Propose an edited question and publish ``question.edit.completed.v1``."""
        proposal = await self._editor.edit(job)
        await self._event_publisher.publish(
            QUESTION_EDIT_COMPLETED_ROUTING_KEY,
            QuestionEditCompleted(
                job_id=job.job_id,
                edit_id=job.edit_id,
                question_id=job.question_id,
                correlation_id=job.correlation_id,
                result_json=proposal,
            ),
        )

    async def handle_terminal_failure(
        self,
        job: BaseJobMessage,
        error: Exception,
    ) -> None:
        """Publish ``question.edit.failed.v1`` after retries are exhausted."""
        if not isinstance(job, QuestionEditRequested):
            return
        await self._event_publisher.publish(
            QUESTION_EDIT_FAILED_ROUTING_KEY,
            QuestionEditFailed(
                job_id=job.job_id,
                edit_id=job.edit_id,
                question_id=job.question_id,
                correlation_id=job.correlation_id,
                error_code=type(error).__name__,
                error_message=str(error) or "Question edit failed",
            ),
        )
