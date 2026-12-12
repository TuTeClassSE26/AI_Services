"""Viewer for every AI call, grouped by feature and sub-call."""

from __future__ import annotations

from pathlib import Path
from secrets import compare_digest
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from app.core import ai_log
from app.core.config import Settings, get_settings
from app.services.ai_log_reader import list_calls, load_call

router = APIRouter()

_VIEWER_PATH = Path(__file__).with_name("ai_logs_viewer.html")


_basic_auth = HTTPBasic(auto_error=False)


def _require_logs(
    settings: Annotated[Settings, Depends(get_settings)],
    credentials: Annotated[HTTPBasicCredentials | None, Depends(_basic_auth)],
) -> Settings:
    password = settings.ai_log_viewer_password
    # The logs hold prompts and student answers: never open to all in production.
    switched_off = settings.app_env == "production" and not password
    if switched_off or not (
        settings.ai_call_log_enabled or settings.student_assessment_debug
    ):
        raise HTTPException(status_code=404, detail="Not found")
    # Any user name is accepted; only the password is shared with the team.
    if password and not (
        credentials and compare_digest(credentials.password.encode(), password.encode())
    ):
        raise HTTPException(
            status_code=401,
            detail="Unauthorized",
            headers={"WWW-Authenticate": 'Basic realm="AI Logs"'},
        )
    return settings


LogSettings = Annotated[Settings, Depends(_require_logs)]


@router.get("/calls")
def list_ai_calls(
    settings: LogSettings,
    limit: int = Query(default=1000, ge=1, le=5000),
) -> dict[str, Any]:
    """Feature catalog plus newest-first call summaries."""
    catalog = [
        {
            "key": key,
            "label": label,
            "subCalls": [{"key": k, "label": v} for k, v in subs.items()],
        }
        for key, (label, subs) in ai_log.CATALOG.items()
    ]
    return {
        "catalog": catalog,
        "recording": settings.ai_call_log_enabled,
        "items": list_calls(settings, limit=limit),
    }


@router.get("/calls/{call_id}")
def get_ai_call(call_id: str, settings: LogSettings) -> dict[str, Any]:
    """One call with its input and output."""
    call = load_call(settings, call_id)
    if call is None:
        raise HTTPException(status_code=404, detail="Log not found")
    return call


def viewer_response() -> HTMLResponse:
    """The single-page viewer; it loads its data from the routes above."""
    return HTMLResponse(content=_VIEWER_PATH.read_text(encoding="utf-8"))


@router.get("/viewer", response_class=HTMLResponse)
def ai_log_viewer(settings: LogSettings) -> HTMLResponse:
    """Open the viewer."""
    return viewer_response()
