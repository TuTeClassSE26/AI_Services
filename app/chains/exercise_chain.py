"""Simple LangChain workflow boundary for structured exercise generation."""

from app.schemas.documents import DocumentChunk
from app.schemas.exercises import ExerciseDifficulty, GeneratedExercise
from app.services.llm_service import LLMService


class ExerciseChain:
    """Turn retrieved context into structured exercises through an LLM later."""

    def __init__(self, llm_service: LLMService) -> None:
        self._llm_service = llm_service

    async def generate(
        self,
        context: list[DocumentChunk],
        difficulty: ExerciseDifficulty,
        question_count: int,
    ) -> list[GeneratedExercise]:
        """Run prompt, LLM, and structured-output steps in a future milestone."""
        del context, difficulty, question_count
        raise NotImplementedError("Exercise chain is not implemented")
