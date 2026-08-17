"""Handler for learning path generation jobs."""

from app.pipelines.learning_path_pipeline import LearningPathPipeline
from app.schemas.learning_paths import LearningPathGenerationJob


class LearningPathHandler:
    def __init__(self, pipeline: LearningPathPipeline) -> None:
        self._pipeline = pipeline

    async def handle(self, job: LearningPathGenerationJob) -> None:
        await self._pipeline.run(job)
