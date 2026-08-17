"""LangChain tool contracts for Backend-owned class data."""

from langchain_core.tools import BaseTool, tool

from app.clients.backend_client import BackendClient


def create_class_tools(backend_client: BackendClient) -> tuple[BaseTool, ...]:
    """Create class tools bound only to the .NET Backend integration."""

    @tool
    async def get_class_information(class_id: str) -> dict[str, object]:
        """Get class information through BackendClient in a future milestone."""
        _ = backend_client
        del class_id
        raise NotImplementedError("Class information tool is not implemented")

    @tool
    async def get_class_students(class_id: str) -> list[dict[str, object]]:
        """Get class students through BackendClient in a future milestone."""
        _ = backend_client
        del class_id
        raise NotImplementedError("Class students tool is not implemented")

    @tool
    async def get_class_summary(class_id: str) -> dict[str, object]:
        """Get a class summary through BackendClient in a future milestone."""
        _ = backend_client
        del class_id
        raise NotImplementedError("Class summary tool is not implemented")

    return get_class_information, get_class_students, get_class_summary
