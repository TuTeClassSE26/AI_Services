"""LangGraph topology assembly for the Teaching Assistant agent."""

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.teaching_assistant.graph.edges import (
    ANALYZE_STUDENT,
    FETCH_STUDENT_DATA,
    GENERATE_ANSWER,
    RETRIEVE_DOCUMENTS,
    ROUTE_TARGETS,
    UNDERSTAND_REQUEST,
)
from app.agents.teaching_assistant.graph.routes import route_request
from app.agents.teaching_assistant.graph.state import TeachingAssistantState
from app.agents.teaching_assistant.nodes import (
    analyze_student,
    fetch_student_data,
    generate_answer,
    retrieve_documents,
    understand_request,
)


def build_teaching_assistant_graph() -> CompiledStateGraph:
    """Build the stateless Teaching Assistant orchestration graph."""
    graph = StateGraph(TeachingAssistantState)

    graph.add_node(UNDERSTAND_REQUEST, understand_request)
    graph.add_node(FETCH_STUDENT_DATA, fetch_student_data)
    graph.add_node(RETRIEVE_DOCUMENTS, retrieve_documents)
    graph.add_node(ANALYZE_STUDENT, analyze_student)
    graph.add_node(GENERATE_ANSWER, generate_answer)

    graph.add_edge(START, UNDERSTAND_REQUEST)
    graph.add_conditional_edges(UNDERSTAND_REQUEST, route_request, ROUTE_TARGETS)
    graph.add_edge(FETCH_STUDENT_DATA, ANALYZE_STUDENT)
    graph.add_edge(ANALYZE_STUDENT, GENERATE_ANSWER)
    graph.add_edge(RETRIEVE_DOCUMENTS, GENERATE_ANSWER)
    graph.add_edge(GENERATE_ANSWER, END)

    return graph.compile()
