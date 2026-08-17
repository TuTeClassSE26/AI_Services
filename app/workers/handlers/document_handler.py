"""Handler for document processing jobs."""

from app.pipelines.document_pipeline import DocumentPipeline
from app.schemas.documents import DocumentProcessJob


class DocumentHandler:
    def __init__(self, pipeline: DocumentPipeline) -> None:
        self._pipeline = pipeline

    async def handle(self, job: DocumentProcessJob) -> None:
        await self._pipeline.run(job)
