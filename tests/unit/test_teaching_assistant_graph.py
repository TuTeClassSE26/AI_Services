"""Structural tests for the scaffolded Teaching Assistant graph."""

import pytest

from app.agents.teaching_assistant.agent import TeachingAssistantAgent
from app.agents.teaching_assistant.graph.builder import (
    build_teaching_assistant_graph,
)
from app.agents.teaching_assistant.graph.routes import route_request
from app.agents.teaching_assistant.graph.state import TeachingAssistantState
from app.agents.teaching_assistant.tools.student_tools import create_student_tools
from app.clients.backend_client import BackendClient
from app.core.config import Settings


def test_graph_builder_compiles_expected_nodes() -> None:
    graph = build_teaching_assistant_graph()

    assert set(graph.get_graph().nodes) == {
        "__start__",
        "__end__",
        "understand_request",
        "fetch_student_data",
        "retrieve_documents",
        "analyze_student",
        "generate_answer",
    }


@pytest.mark.parametrize(
    ("intent", "expected_route"),
    [
        ("student_analysis", "student"),
        ("document_question", "document"),
        ("general", "general"),
        ("unknown", "general"),
    ],
)
def test_route_request(intent: str, expected_route: str) -> None:
    state: TeachingAssistantState = {"intent": intent}

    assert route_request(state) == expected_route


def test_student_tools_bind_to_backend_without_external_call() -> None:
    tools = create_student_tools(BackendClient(Settings()))

    assert [tool.name for tool in tools] == [
        "get_student_profile",
        "get_student_scores",
        "get_student_progress",
    ]


@pytest.mark.asyncio
async def test_agent_invocation_requires_no_external_service() -> None:
    agent = TeachingAssistantAgent()
    state: TeachingAssistantState = {
        "teacher_id": "teacher-1",
        "request": "Hello",
        "messages": [],
    }

    result = await agent.invoke(state)

    assert result["intent"] == "general"
    assert "answer" not in result
