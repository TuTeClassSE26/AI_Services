"""HTTP batch must reject empty answers before any question is graded."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.api.v1.essay_grading import get_grading_pipeline
from app.main import app
from app.pipelines.essay_grading_pipeline import EssayGradingPipeline
from fastapi.testclient import TestClient


@pytest.mark.parametrize("prefix", ["essay-grading", "essay_grading"])
@pytest.mark.parametrize(
    "empty_answer",
    [
        {},
        {"studentAnswerText": ""},
        {"studentAnswerText": " \n\t "},
        {"studentSteps": []},
        {"studentSteps": [{"stepIndex": 1, "rawText": " ", "confidence": 1.0}]},
    ],
)
def test_http_batch_rejects_empty_work_before_grading(prefix, empty_answer):
    alignment, retrieval, generator = AsyncMock(), AsyncMock(), AsyncMock()
    pipeline = EssayGradingPipeline(alignment, retrieval, generator)
    pipeline.grade_single_question = AsyncMock()
    submission_id = str(uuid4())
    payload = {
        "submissionId": submission_id,
        "questions": [
            {
                "submissionId": submission_id,
                "questionId": str(uuid4()),
                "rawProblem": "Solve x + 1 = 2",
                "studentAnswerText": "x = 1",
            },
            {
                "submissionId": submission_id,
                "questionId": str(uuid4()),
                "rawProblem": "Solve x + 2 = 3",
                **empty_answer,
            },
        ],
    }
    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_grading_pipeline] = lambda: pipeline
    try:
        with TestClient(app) as client:
            response = client.post(
                f"/api/v1/{prefix}/evaluate-submission-questions", json=payload
            )
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)

    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid essay grading input"}
    pipeline.grade_single_question.assert_not_awaited()
    alignment.evaluate_steps_tiered.assert_not_awaited()
    retrieval.retrieve_reference_rubrics.assert_not_awaited()
    generator.generate_rubric_for_question.assert_not_awaited()
