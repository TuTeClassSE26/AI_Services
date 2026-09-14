"""Debug HTTP routes are 404 unless CONTENT_PROCESSING_DEBUG is on."""

from app.core.config import Settings, get_settings
from app.main import app
from fastapi.testclient import TestClient


def test_content_processing_viewer_hidden_when_debug_disabled() -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None,
        content_processing_debug=False,
    )
    try:
        client = TestClient(app)
        response = client.get("/api/v1/content-processing/viewer")
        assert response.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_content_processing_viewer_renders_when_debug_enabled() -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None,
        content_processing_debug=True,
    )
    try:
        client = TestClient(app)
        response = client.get("/api/v1/content-processing/viewer")
        assert response.status_code == 200
        assert "Content Processing (debug)" in response.text
        assert "content.process.requested.v1" in response.text
    finally:
        app.dependency_overrides.clear()
