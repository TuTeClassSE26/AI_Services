"""Stable node names and route-to-node transitions used by graph assembly.

This module contains graph topology metadata only. Business routing decisions
belong in ``routes.py`` and feature behavior belongs in individual nodes.
"""

from app.agents.teaching_assistant.graph.routes import TeachingAssistantRoute

UNDERSTAND_REQUEST = "understand_request"
FETCH_STUDENT_DATA = "fetch_student_data"
RETRIEVE_DOCUMENTS = "retrieve_documents"
ANALYZE_STUDENT = "analyze_student"
GENERATE_ANSWER = "generate_answer"

ROUTE_TARGETS: dict[TeachingAssistantRoute, str] = {
    "student": FETCH_STUDENT_DATA,
    "document": RETRIEVE_DOCUMENTS,
    "general": GENERATE_ANSWER,
}
