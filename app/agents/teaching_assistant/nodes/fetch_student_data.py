"""Backend business-data retrieval node."""

from app.agents.teaching_assistant.graph.state import TeachingAssistantState


async def fetch_student_data(
    state: TeachingAssistantState,
) -> TeachingAssistantState:
    """Fetch student data through LangChain tools and BackendClient later."""
    del state
    # TODO: invoke injected student/attendance/assignment tools.
    return {}
