"""Handler for learning path generation jobs."""

from app.pipelines.learning_path_pipeline import LearningPathPipeline
from app.schemas.learning_paths import LearningPathGenerationJob


class LearningPathHandler:
    """Delegate learning-path commands to the injected pipeline."""

    def __init__(self, pipeline: LearningPathPipeline) -> None:
        self._pipeline = pipeline

    async def handle(self, job: LearningPathGenerationJob) -> None:
        """Run the injected pipeline; propagate failures to the consumer."""
        await self._pipeline.run(job)
