"""Learning path generation pipeline skeleton."""

from app.clients.backend_client import BackendClient
from app.schemas.learning_paths import LearningPath, LearningPathGenerationJob
from app.services.llm_service import LLMService


class LearningPathPipeline:
    """Coordinate learning context and structured path generation."""

    def __init__(self, backend_client: BackendClient, llm_service: LLMService) -> None:
        self._backend_client = backend_client
        self._llm_service = llm_service

    async def run(self, job: LearningPathGenerationJob) -> LearningPath:
        """Generate a learning path in a future implementation milestone."""
        del job
        raise NotImplementedError("Learning path pipeline is not implemented")
