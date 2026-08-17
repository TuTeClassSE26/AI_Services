"""RAG document-retrieval node."""

from app.agents.teaching_assistant.graph.state import TeachingAssistantState


async def retrieve_documents(
    state: TeachingAssistantState,
) -> TeachingAssistantState:
    """Retrieve relevant document chunks through the retrieval layer later."""
    del state
    # TODO: invoke an injected document retrieval tool.
    return {}
