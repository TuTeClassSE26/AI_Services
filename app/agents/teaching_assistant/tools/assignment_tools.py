"""LangChain tool contracts for Backend-owned assignment data."""

from langchain_core.tools import BaseTool, tool

from app.clients.backend_client import BackendClient


def create_assignment_tools(backend_client: BackendClient) -> tuple[BaseTool, ...]:
    """Create assignment tools bound only to the .NET Backend integration."""

    @tool
    async def get_assignments(class_id: str) -> list[dict[str, object]]:
        """Get class assignments through BackendClient in a future milestone."""
        _ = backend_client
        del class_id
        raise NotImplementedError("Assignments tool is not implemented")

    @tool
    async def get_student_assignment_results(
        student_id: str,
        assignment_id: str | None = None,
    ) -> list[dict[str, object]]:
        """Get assignment results through BackendClient in a future milestone."""
        _ = backend_client
        del student_id, assignment_id
        raise NotImplementedError("Assignment results tool is not implemented")

    return get_assignments, get_student_assignment_results
