"""LangChain tool contracts for Backend-owned attendance data."""

from langchain_core.tools import BaseTool, tool

from app.clients.backend_client import BackendClient


def create_attendance_tools(backend_client: BackendClient) -> tuple[BaseTool, ...]:
    """Create attendance tools bound only to the .NET Backend integration."""

    @tool
    async def get_student_attendance(student_id: str) -> list[dict[str, object]]:
        """Get student attendance through BackendClient in a future milestone."""
        _ = backend_client
        del student_id
        raise NotImplementedError("Student attendance tool is not implemented")

    @tool
    async def get_class_attendance(class_id: str) -> list[dict[str, object]]:
        """Get class attendance through BackendClient in a future milestone."""
        _ = backend_client
        del class_id
        raise NotImplementedError("Class attendance tool is not implemented")

    return get_student_attendance, get_class_attendance
