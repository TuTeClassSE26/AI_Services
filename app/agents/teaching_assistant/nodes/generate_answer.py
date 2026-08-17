"""Final answer-generation node."""

from app.agents.teaching_assistant.graph.state import TeachingAssistantState


async def generate_answer(
    state: TeachingAssistantState,
) -> TeachingAssistantState:
    """Generate the teacher-facing response through an injected LLM later."""
    del state
    # TODO: invoke the answer prompt and LLM service.
    return {}
