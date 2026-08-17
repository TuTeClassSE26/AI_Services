"""Handler for document summarization jobs."""

from app.pipelines.summarization_pipeline import SummarizationPipeline
from app.schemas.documents import DocumentSummarizationJob


class SummarizationHandler:
    def __init__(self, pipeline: SummarizationPipeline) -> None:
        self._pipeline = pipeline

    async def handle(self, job: DocumentSummarizationJob) -> None:
        await self._pipeline.run(job)
