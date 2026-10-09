"""Teacher extraction is an internal production route, independent of attempts."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.api.v1.essay_grading import get_reference_pipeline
from app.core.exceptions import PermanentJobError, RetryableJobError
from app.main import app
from app.schemas.teacher_reference import ExtractTeacherReferenceRequest
from fastapi.testclient import TestClient


def payload():
    return {
        "jobId": str(uuid4()),
        "assignmentId": str(uuid4()),
        "questionId": str(uuid4()),
        "referenceVersion": 3,
        "teacherReference": {"text": "Solution", "attachments": []},
    }


@pytest.mark.parametrize("prefix", ["essay-grading", "essay_grading"])
def test_extract_reference_http_preserves_contract(prefix):
    body = payload()
    pipeline = AsyncMock()
    pipeline.extract_teacher_reference.return_value = {
        **body,
        "status": "ready",
        "rawSolution": "Solution",
        "processed": {"key": "content/job/teacher-reference.json"},
    }
    app.dependency_overrides[get_reference_pipeline] = lambda: pipeline
    try:
        response = TestClient(app).post(
            f"/api/v1/{prefix}/extract-teacher-reference", json=body
        )
        assert response.status_code == 200
        assert response.json()["referenceVersion"] == 3
        assert response.json()["rawSolution"] == "Solution"
        assert "attemptId" not in response.json()
    finally:
        app.dependency_overrides.pop(get_reference_pipeline, None)


@pytest.mark.parametrize(
    "error,status",
    [(PermanentJobError("bad"), 400), (RetryableJobError("storage"), 503)],
)
def test_extract_reference_http_maps_storage_errors(error, status):
    pipeline = AsyncMock()
    pipeline.extract_teacher_reference.side_effect = error
    app.dependency_overrides[get_reference_pipeline] = lambda: pipeline
    try:
        response = TestClient(app).post(
            "/api/v1/essay-grading/extract-teacher-reference", json=payload()
        )
        assert response.status_code == status
    finally:
        app.dependency_overrides.pop(get_reference_pipeline, None)


def test_empty_reference_rejected():
    body = payload()
    body["teacherReference"]["text"] = "  "
    with pytest.raises(ValueError, match="text or attachments"):
        ExtractTeacherReferenceRequest.model_validate(body)


@pytest.mark.parametrize("field", ["attachmentId", "orderIndex"])
def test_duplicate_attachment_identity_or_order_rejected(field):
    body = payload()
    first = {
        "attachmentId": str(uuid4()),
        "orderIndex": 0,
        "kind": "pdf",
        "source": {"key": "a"},
        "fileName": "a.pdf",
    }
    second = {**first, "attachmentId": str(uuid4()), "orderIndex": 1}
    second[field] = first[field]
    body["teacherReference"]["attachments"] = [first, second]
    with pytest.raises(ValueError, match="Duplicate"):
        ExtractTeacherReferenceRequest.model_validate(body)
