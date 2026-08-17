"""Student-learning analysis node."""

from app.agents.teaching_assistant.graph.state import TeachingAssistantState


async def analyze_student(
    state: TeachingAssistantState,
) -> TeachingAssistantState:
    """Analyze Backend-supplied student context through a chain later."""
    del state
    # TODO: invoke the injected student analysis chain.
    return {}
