"""Shared pytest fixtures — keep unit/integration tests from polluting debug logs."""

from __future__ import annotations

import pytest
from app.core.config import get_settings


@pytest.fixture(autouse=True)
def _disable_student_assessment_debug_disk(monkeypatch: pytest.MonkeyPatch):
    """Do not write student-assessment JSON under debug/ during pytest.

    Dedicated debug tests pass an explicit Settings(tmp_path) to maybe_start.
    """
    monkeypatch.setenv("STUDENT_ASSESSMENT_DEBUG", "false")
    monkeypatch.setenv("AI_CALL_LOG_ENABLED", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
