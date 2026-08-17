"""Document summarization pipeline skeleton."""

from app.chains.summarization_chain import SummarizationChain
from app.retrieval.retriever import DocumentRetriever
from app.schemas.documents import DocumentSummarizationJob, DocumentSummary


class SummarizationPipeline:
    """Coordinate context retrieval and document summarization."""

    def __init__(
        self,
        retriever: DocumentRetriever,
        summarization_chain: SummarizationChain,
    ) -> None:
        self._retriever = retriever
        self._summarization_chain = summarization_chain

    async def run(self, job: DocumentSummarizationJob) -> DocumentSummary:
        """Summarize a document in a future implementation milestone."""
        del job
        raise NotImplementedError("Summarization pipeline is not implemented")
