"""Exercise generation pipeline skeleton."""

from app.chains.exercise_chain import ExerciseChain
from app.retrieval.retriever import DocumentRetriever
from app.schemas.exercises import ExerciseGenerationJob, GeneratedExercise


class ExercisePipeline:
    """Coordinate context retrieval and structured exercise generation."""

    def __init__(
        self,
        retriever: DocumentRetriever,
        exercise_chain: ExerciseChain,
    ) -> None:
        self._retriever = retriever
        self._exercise_chain = exercise_chain

    async def run(self, job: ExerciseGenerationJob) -> list[GeneratedExercise]:
        """Generate exercises in a future implementation milestone."""
        del job
        raise NotImplementedError("Exercise pipeline is not implemented")
