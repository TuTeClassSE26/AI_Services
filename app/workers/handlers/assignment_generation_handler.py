"""RabbitMQ handler for assignment generation jobs."""

import re
from typing import Any

from app.messaging.publisher import MessagePublisher
from app.schemas.assignment_generation import (
    ASSIGNMENT_GENERATION_COMPLETED_ROUTING_KEY,
    ASSIGNMENT_GENERATION_FAILED_ROUTING_KEY,
    ASSIGNMENT_GENERATION_PROGRESS_ROUTING_KEY,
    AssignmentGenerationCompleted,
    AssignmentGenerationFailed,
    AssignmentGenerationProgress,
    AssignmentGenerationRequested,
)
from app.schemas.jobs import BaseJobMessage
from app.services.assignment_generation.pipeline import AssignmentGenerationPipeline

_NON_TEXT_CONTROLS = re.compile(r"[\x00-\x08\x0b-\x1f]")


def _strip_non_text_controls(value: Any) -> Any:
    """Keep generated JSON safe for PostgreSQL text and jsonb columns."""
    if isinstance(value, str):
        return _NON_TEXT_CONTROLS.sub("", value)
    if isinstance(value, list):
        return [_strip_non_text_controls(item) for item in value]
    if isinstance(value, dict):
        return {key: _strip_non_text_controls(item) for key, item in value.items()}
    return value


class AssignmentGenerationHandler:
    """Generate an assignment and publish progress, completed, and failed events."""

    def __init__(
        self,
        pipeline: AssignmentGenerationPipeline,
        event_publisher: MessagePublisher,
    ) -> None:
        self._pipeline = pipeline
        self._event_publisher = event_publisher

    async def handle(self, job: AssignmentGenerationRequested) -> None:
        """Process an assignment generation job."""

        async def on_progress(completed: int, total: int) -> None:
            await self._event_publisher.publish(
                ASSIGNMENT_GENERATION_PROGRESS_ROUTING_KEY,
                AssignmentGenerationProgress(
                    job_id=job.job_id,
                    correlation_id=job.correlation_id,
                    completed_questions=completed,
                    total_questions=total,
                    stage="generating" if completed else "planning",
                ),
            )

        result = await self._pipeline.run(
            job.request,
            on_progress=on_progress,
            job_id=str(job.job_id),
        )
        await self._event_publisher.publish(
            ASSIGNMENT_GENERATION_COMPLETED_ROUTING_KEY,
            AssignmentGenerationCompleted(
                job_id=job.job_id,
                correlation_id=job.correlation_id,
                questions=[
                    type(question).model_validate(
                        _strip_non_text_controls(question.model_dump())
                    )
                    for question in result.questions
                ],
            ),
        )

    async def handle_terminal_failure(
        self,
        job: BaseJobMessage,
        error: Exception,
    ) -> None:
        """Publish the terminal result for a failed job."""
        if not isinstance(job, AssignmentGenerationRequested):
            return
        await self._event_publisher.publish(
            ASSIGNMENT_GENERATION_FAILED_ROUTING_KEY,
            AssignmentGenerationFailed(
                job_id=job.job_id,
                correlation_id=job.correlation_id,
                error_code=type(error).__name__,
                error_message=str(error) or "Assignment generation failed",
            ),
        )
