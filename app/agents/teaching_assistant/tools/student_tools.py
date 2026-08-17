"""LangChain tool contracts for Backend-owned student data."""

from langchain_core.tools import BaseTool, tool

from app.clients.backend_client import BackendClient


def create_student_tools(backend_client: BackendClient) -> tuple[BaseTool, ...]:
    """Create student tools bound only to the .NET Backend integration."""

    @tool
    async def get_student_profile(student_id: str) -> dict[str, object]:
        """Get a student profile through BackendClient in a future milestone."""
        _ = backend_client
        del student_id
        raise NotImplementedError("Student profile tool is not implemented")

    @tool
    async def get_student_scores(student_id: str) -> list[dict[str, object]]:
        """Get student scores through BackendClient in a future milestone."""
        _ = backend_client
        del student_id
        raise NotImplementedError("Student scores tool is not implemented")

    @tool
    async def get_student_progress(student_id: str) -> dict[str, object]:
        """Get student progress through BackendClient in a future milestone."""
        _ = backend_client
        del student_id
        raise NotImplementedError("Student progress tool is not implemented")

    return get_student_profile, get_student_scores, get_student_progress
