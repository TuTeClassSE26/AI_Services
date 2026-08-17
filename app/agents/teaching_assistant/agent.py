"""Public facade for the Teaching Assistant LangGraph workflow."""

from typing import cast

from langgraph.graph.state import CompiledStateGraph

from app.agents.teaching_assistant.graph.builder import (
    build_teaching_assistant_graph,
)
from app.agents.teaching_assistant.graph.state import TeachingAssistantState


class TeachingAssistantAgent:
    """Expose the Teaching Assistant graph without leaking graph internals."""

    def __init__(self, graph: CompiledStateGraph | None = None) -> None:
        self._graph = graph or build_teaching_assistant_graph()

    @property
    def graph(self) -> CompiledStateGraph:
        """Return the compiled graph for runtime diagnostics and testing."""
        return self._graph

    async def invoke(
        self, state: TeachingAssistantState
    ) -> TeachingAssistantState:
        """Run one stateless invocation with context supplied by the Backend."""
        result = await self._graph.ainvoke(state)
        return cast(TeachingAssistantState, result)
