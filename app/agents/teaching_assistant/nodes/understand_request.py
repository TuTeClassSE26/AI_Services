"""Intent and entity-understanding node."""

from app.agents.teaching_assistant.graph.state import TeachingAssistantState


async def understand_request(
    state: TeachingAssistantState,
) -> TeachingAssistantState:
    """Identify intent and entity references in a future LLM implementation.

    The scaffold preserves a caller-provided intent and otherwise chooses the
    non-specialized route. It does not classify text or call an LLM.
    """
    return {"intent": state.get("intent", "general")}
