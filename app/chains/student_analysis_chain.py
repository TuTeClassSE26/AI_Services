"""Simple LangChain workflow boundary for structured student analysis."""

from collections.abc import Mapping
from uuid import UUID

from app.schemas.students import StudentAnalysisResult
from app.services.llm_service import LLMService


class StudentAnalysisChain:
    """Turn Backend-owned student context into structured analysis later."""

    def __init__(self, llm_service: LLMService) -> None:
        self._llm_service = llm_service

    async def analyze(
        self,
        student_id: UUID,
        context: Mapping[str, object],
    ) -> StudentAnalysisResult:
        """Run analysis prompt and structured-output steps in a future milestone."""
        del student_id, context
        raise NotImplementedError("Student analysis chain is not implemented")
