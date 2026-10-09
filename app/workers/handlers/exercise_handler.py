"""Handler for exercise generation jobs."""

from app.pipelines.exercise_pipeline import ExercisePipeline
from app.schemas.exercises import ExerciseGenerationJob


class ExerciseHandler:
    """Delegate exercise-generation commands to the injected pipeline."""

    def __init__(self, pipeline: ExercisePipeline) -> None:
        self._pipeline = pipeline

    async def handle(self, job: ExerciseGenerationJob) -> None:
        """Run the injected pipeline; propagate failures to the consumer."""
        await self._pipeline.run(job)
