"""Handler for document summarization jobs."""

from app.pipelines.summarization_pipeline import SummarizationPipeline
from app.schemas.documents import DocumentSummarizationJob


class SummarizationHandler:
    """Delegate summarization commands to the injected pipeline."""

    def __init__(self, pipeline: SummarizationPipeline) -> None:
        self._pipeline = pipeline

    async def handle(self, job: DocumentSummarizationJob) -> None:
        """Run the injected pipeline; propagate failures to the consumer."""
        await self._pipeline.run(job)
