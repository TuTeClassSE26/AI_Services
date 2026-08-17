"""Service health endpoint."""

from fastapi import APIRouter

from app.schemas.common import HealthResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def get_health() -> HealthResponse:
    """Return a lightweight liveness response."""
    return HealthResponse(status="ok", service="ai-services")
