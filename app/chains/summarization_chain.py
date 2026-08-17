"""Simple LangChain workflow boundary for document summarization."""

from app.services.llm_service import LLMService


class SummarizationChain:
    """Turn document content into a summary through an LLM later."""

    def __init__(self, llm_service: LLMService) -> None:
        self._llm_service = llm_service

    async def summarize(self, content: str) -> str:
        """Run prompt and LLM summarization steps in a future milestone."""
        del content
        raise NotImplementedError("Summarization chain is not implemented")
