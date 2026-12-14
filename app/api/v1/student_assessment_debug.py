"""Debug viewer for student-assessment AI insight calls (JSON on disk, no DB)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse

from app.api.v1.ai_logs import viewer_response
from app.core.config import Settings, get_settings
from app.services.student_insight_debug import (
    list_debug_logs,
    load_debug_log,
    resolve_debug_dir,
)

router = APIRouter()


def _require_debug(
    settings: Annotated[Settings, Depends(get_settings)],
) -> Settings:
    if not settings.student_assessment_debug:
        raise HTTPException(status_code=404, detail="Not found")
    return settings


DebugSettings = Annotated[Settings, Depends(_require_debug)]


@router.get("/logs")
async def list_student_assessment_debug_logs(
    settings: DebugSettings,
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    """Newest-first call summaries."""
    items = list_debug_logs(settings=settings, limit=limit)
    return {
        "dir": str(resolve_debug_dir(settings)),
        "count": len(items),
        "items": items,
    }


@router.get("/logs/{call_id}")
async def get_student_assessment_debug_log(
    call_id: str,
    settings: DebugSettings,
) -> dict[str, Any]:
    """Return one saved insight debug log, or 404 when the id is unknown."""

    data = load_debug_log(call_id, settings=settings)
    if data is None:
        raise HTTPException(status_code=404, detail="Debug log not found")
    return data


@router.get("/viewer", response_class=HTMLResponse)
async def student_assessment_debug_viewer(settings: DebugSettings) -> HTMLResponse:
    """Kept address of the old viewer; serves the viewer for all AI features."""
    return viewer_response()
