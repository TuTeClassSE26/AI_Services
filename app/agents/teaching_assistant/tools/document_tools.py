"""LangChain tool contracts for RAG document retrieval."""

from langchain_core.tools import BaseTool, tool

from app.retrieval.retriever import DocumentRetriever


def create_document_tools(retriever: DocumentRetriever) -> tuple[BaseTool, ...]:
    """Create document tools bound to the RAG retrieval boundary."""

    @tool
    async def search_documents(query: str) -> list[dict[str, object]]:
        """Search document chunks through the retrieval layer in a later milestone."""
        _ = retriever
        del query
        raise NotImplementedError("Document search tool is not implemented")

    @tool
    async def get_document_context(document_id: str) -> list[dict[str, object]]:
        """Get document context through the retrieval layer in a later milestone."""
        _ = retriever
        del document_id
        raise NotImplementedError("Document context tool is not implemented")

    return search_documents, get_document_context
