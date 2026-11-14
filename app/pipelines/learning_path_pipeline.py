"""Learning path content pipeline (queue entry, reserved).

The active integration is synchronous HTTP: POST /api/v1/learning-paths/content.
This pipeline wraps the same service so a RabbitMQ handler can be wired later
without new business logic (see docs/LEARNING_PATH.md, "Queue mode").
"""

from app.schemas.learning_paths import (
    LearningPathContentResult,
    LearningPathGenerationJob,
)
from app.services.learning_path_content import (
    StructuredLLM,
    generate_learning_path_content,
)


class LearningPathPipeline:
    """Generate learning path content for a queued job."""

    def __init__(self, llm: StructuredLLM) -> None:
        self._llm = llm

    async def run(self, job: LearningPathGenerationJob) -> LearningPathContentResult:
        """Run the shared content service on the job request."""
        return await generate_learning_path_content(job.request, self._llm)
