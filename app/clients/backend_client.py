"""Thin client for internal .NET Backend APIs."""

from uuid import UUID

from app.core.config import Settings
from app.schemas.jobs import AIJobUpdate


class BackendClient:
    """Communicate with Backend-owned data through internal HTTP APIs only."""

    def __init__(self, settings: Settings) -> None:
        self._base_url = settings.backend_internal_base_url
        self._api_key = settings.backend_internal_api_key

    async def update_ai_job(self, job_id: UUID, update: AIJobUpdate) -> None:
        """Send a status update to Backend; currently raises NotImplementedError."""
        del job_id, update
        raise NotImplementedError("Backend integration is not implemented")
