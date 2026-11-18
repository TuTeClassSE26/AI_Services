"""Unit tests for student assessment AI debug JSON logs."""

from __future__ import annotations

from pathlib import Path

from app.core.config import Settings
from app.schemas.student_insight import (
    AIInsightStatus,
    AIInsightType,
    ScopedInsightRequest,
    StructuredAIInsightsResponse,
)
from app.services.student_insight_debug import (
    StudentInsightDebugSession,
    list_debug_logs,
    load_debug_log,
)


def test_debug_session_writes_json(tmp_path: Path):
    settings = Settings(
        student_assessment_debug=True,
        student_assessment_debug_dir=str(tmp_path),
    )
    request = ScopedInsightRequest.model_validate(
        {
            "scope": "KNOWLEDGE",
            "targetRef": "cd.ch01",
            "assessments": [
                {
                    "assessmentId": "A1",
                    "displayLabel": "Chương 1",
                    "dimension": "KNOWLEDGE",
                    "evidenceIds": ["E1"],
                }
            ],
            "constraints": {
                "allowedAssessmentRefs": ["A1"],
                "allowedEvidenceIds": ["E1"],
            },
        }
    )
    session = StudentInsightDebugSession.maybe_start(
        request, model="gpt-test", settings=settings
    )
    assert session is not None
    session.record_llm_turn(
        messages=[
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "user pack"},
        ],
        raw_output={"insights": [{"type": "WEAKNESS", "interpretation": "ok"}]},
        input_tokens=1200,
        output_tokens=340,
        cached_tokens=100,
        reasoning_tokens=0,
    )
    response = StructuredAIInsightsResponse(
        scope=request.scope,
        targetRef=request.target_ref,
        status=AIInsightStatus.READY,
        insights=[
            {
                "insightId": "INS-1",
                "type": AIInsightType.WEAKNESS,
                "interpretation": "Em còn gặp khó khăn.",
                "evidenceIds": ["E1"],
            }
        ],
    )
    path = session.finish(response)
    session.close()
    assert path is not None and path.is_file()

    rows = list_debug_logs(settings=settings)
    assert len(rows) == 1
    assert rows[0]["purpose"] == "KNOWLEDGE"
    assert rows[0]["purposeLabel"] == "Đánh giá sâu chủ đề kiến thức"
    assert rows[0]["targetRef"] == "cd.ch01"
    assert rows[0]["inputTokens"] == 1200
    assert rows[0]["outputTokens"] == 340
    assert rows[0]["totalTokens"] == 1540

    doc = load_debug_log(rows[0]["id"], settings=settings)
    assert doc is not None
    assert doc["request"]["targetRef"] == "cd.ch01"
    assert len(doc["llmTurns"]) == 1
    assert doc["llmTurns"][0]["messages"][0]["role"] == "system"
    assert doc["llmTurns"][0]["inputTokens"] == 1200
    assert doc["llmTurns"][0]["outputTokens"] == 340
    assert doc["totals"]["inputTokens"] == 1200
    assert doc["totals"]["outputTokens"] == 340
    assert doc["totals"]["cachedTokens"] == 100
    assert doc["response"]["status"] == "READY"


def test_debug_disabled_returns_none(tmp_path: Path):
    settings = Settings(
        student_assessment_debug=False,
        student_assessment_debug_dir=str(tmp_path),
    )
    request = ScopedInsightRequest.model_validate(
        {
            "scope": "OVERVIEW",
            "assessments": [{"assessmentId": "A1", "displayLabel": "Tổng quan"}],
        }
    )
    assert (
        StudentInsightDebugSession.maybe_start(
            request, model="gpt-test", settings=settings
        )
        is None
    )
