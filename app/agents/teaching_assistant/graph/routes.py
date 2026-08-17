"""Pure conditional-routing decisions for the Teaching Assistant graph."""

from typing import Literal

from app.agents.teaching_assistant.graph.state import TeachingAssistantState

TeachingAssistantRoute = Literal["student", "document", "general"]

STUDENT_INTENTS = frozenset({"student_analysis", "class_analysis"})
DOCUMENT_INTENTS = frozenset({"document_question", "assignment_question"})


def route_request(state: TeachingAssistantState) -> TeachingAssistantRoute:
    """Route an identified intent without performing AI classification.

    The future intent-classification node will populate ``intent``. Unknown or
    absent intents safely follow the general path in this scaffold.
    """
    intent = state.get("intent", "general")
    if intent in STUDENT_INTENTS:
        return "student"
    if intent in DOCUMENT_INTENTS:
        return "document"
    return "general"
