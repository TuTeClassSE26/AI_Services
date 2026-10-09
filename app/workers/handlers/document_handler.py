"""Handler for document processing jobs."""

from app.pipelines.document_pipeline import DocumentPipeline
from app.schemas.documents import DocumentProcessJob


class DocumentHandler:
    """Delegate document-processing commands to the injected pipeline."""

    def __init__(self, pipeline: DocumentPipeline) -> None:
        self._pipeline = pipeline

    async def handle(self, job: DocumentProcessJob) -> None:
        """Run the injected pipeline; propagate failures to the consumer."""
        await self._pipeline.run(job)
