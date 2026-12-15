"""AI call logging and the grouped viewer."""

from __future__ import annotations

import json
import os
import time
from collections import Counter
from types import SimpleNamespace

import pytest
from app.api.usage_middleware import ai_usage_headers
from app.api.v1 import ai_logs
from app.clients.openai_client import OpenAIClient
from app.core import ai_log
from app.core.config import get_settings
from app.main import app
from app.services.ai_log_reader import list_calls, load_call
from app.services.question_tagging import tag_questions
from fastapi import FastAPI
from fastapi.testclient import TestClient


@pytest.fixture
def log_settings(monkeypatch: pytest.MonkeyPatch, tmp_path):
    monkeypatch.setenv("AI_CALL_LOG_ENABLED", "true")
    monkeypatch.setenv("AI_CALL_LOG_DIR", str(tmp_path / "calls"))
    monkeypatch.setenv("ASSIGNMENT_GENERATION_DEBUG_DIR", str(tmp_path / "assign"))
    monkeypatch.setenv("STUDENT_ASSESSMENT_DEBUG", "true")
    monkeypatch.setenv("STUDENT_ASSESSMENT_DEBUG_DIR", str(tmp_path / "student"))
    get_settings.cache_clear()
    return get_settings()


def _fake_openai(response):
    async def reply(**_kwargs):
        return response

    return SimpleNamespace(embeddings=SimpleNamespace(create=reply))


async def test_openai_call_is_written_with_usage(log_settings) -> None:
    client = OpenAIClient(log_settings.model_copy(update={"openai_api_key": "test"}))
    client._client = _fake_openai(
        SimpleNamespace(
            data=[SimpleNamespace(embedding=[0.1, 0.2])],
            usage=SimpleNamespace(prompt_tokens=7),
        )
    )

    await client.create_embeddings(["xin chào"], model="text-embedding-3-small")

    [row] = list_calls(log_settings)
    assert (row["feature"], row["status"]) == ("other", "OK")
    assert row["tokens"]["input"] == 7
    call = load_call(log_settings, row["id"])
    assert call["output"] == {"vectors": 1, "dimension": 2}


async def test_feature_comes_from_the_calling_service(log_settings) -> None:
    class Stub:
        async def create_structured_completion(self, *args, **kwargs):
            with ai_log.capture(
                provider="openai", operation="x", model="m", request={}
            ):
                raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        await tag_questions(_tagging_request(), Stub())

    [row] = list_calls(log_settings)
    assert (row["feature"], row["subCall"]) == ("question_tagging", "TAG")
    assert row["status"] == "FAILED"


def _tagging_request():
    from app.schemas.question_tagging import QuestionTaggingRequest

    return QuestionTaggingRequest.model_validate(
        {
            "catalog": [
                {
                    "knowledgeNodeId": "11111111-1111-1111-1111-111111111111",
                    "chapterName": "C",
                    "lessonName": "L",
                    "knowledgeName": "K",
                }
            ],
            "questions": [
                {"questionId": "22222222-2222-2222-2222-222222222222", "stem": "1+1?"}
            ],
        }
    )


def test_old_dumps_are_listed_and_viewer_serves(log_settings, tmp_path) -> None:
    (tmp_path / "student").mkdir()
    (tmp_path / "student" / "run1.json").write_text(
        json.dumps({"purpose": "KNOWLEDGE", "llmTurns": [{"inputTokens": 3}]}),
        encoding="utf-8",
    )
    (tmp_path / "assign").mkdir()
    turn = {"phase": "verify_mcq", "operation": "McqReviewFixResult"}
    (tmp_path / "assign" / "job1.json").write_text(
        json.dumps({"job_id": "job1", "turns": [turn]}), encoding="utf-8"
    )

    with TestClient(app) as client:
        body = client.get("/api/v1/ai-logs/calls").json()
        old_page = client.get("/api/v1/student-assessment/debug/viewer")

    assert {(i["feature"], i["subCall"]) for i in body["items"]} == {
        ("student_assessment", "KNOWLEDGE"),
        ("assignment_generation", "REVIEW_FIX"),
    }
    assert "AI Logs" in old_page.text


def test_inline_images_are_not_stored() -> None:
    safe = ai_log._safe({"url": "data:image/png;base64," + "A" * 50})

    assert "AAAA" not in safe["url"]


def test_requests_with_one_run_id_share_a_group(log_settings) -> None:
    probe = FastAPI()
    probe.middleware("http")(ai_usage_headers)

    @probe.get("/probe")
    async def call_twice() -> None:
        for _ in range(2):
            with ai_log.capture(
                provider="openai", operation="x", model="m", request={}
            ):
                pass

    with TestClient(probe) as client:
        client.get("/probe", headers={"x-ai-run-id": "press-1"})
        client.get("/probe", headers={"x-ai-run-id": "press-1"})
        client.get("/probe")

    runs = Counter(row["runId"] for row in list_calls(log_settings))
    assert sorted(runs.values()) == [2, 4]


@pytest.mark.parametrize(
    ("password", "sent", "status"),
    [
        ("", None, 404),
        ("s3cret", None, 401),
        ("s3cret", ("team", "wrong"), 401),
        ("s3cret", ("team", "s3cret"), 200),
    ],
)
def test_viewer_in_production_needs_the_password(
    log_settings, password, sent, status
) -> None:
    probe = FastAPI()
    probe.include_router(ai_logs.router)
    probe.dependency_overrides[get_settings] = lambda: log_settings.model_copy(
        update={"app_env": "production", "ai_log_viewer_password": password}
    )

    with TestClient(probe) as client:
        for path in ("/viewer", "/calls"):
            assert client.get(path, auth=sent).status_code == status


@pytest.mark.parametrize(("days", "kept"), [("14", False), ("0", True)])
def test_logs_past_retention_are_deleted(
    monkeypatch: pytest.MonkeyPatch, tmp_path, days, kept
) -> None:
    monkeypatch.setenv("AI_LOG_RETENTION_DAYS", days)
    get_settings.cache_clear()
    old, fresh = tmp_path / "old.json", tmp_path / "fresh.json"
    old.write_text("{}")
    fresh.write_text("{}")
    fifteen_days_ago = time.time() - 15 * 86_400
    os.utime(old, (fifteen_days_ago, fifteen_days_ago))

    ai_log.prune_old_logs(tmp_path)

    assert (old.exists(), fresh.exists()) == (kept, True)


def test_old_embedding_calls_move_to_the_pipeline_of_their_run(log_settings) -> None:
    directory = ai_log.log_dir()
    directory.mkdir(parents=True)
    for index, (feature, sub, operation) in enumerate(
        [
            ("assignment_generation", "MCQ", "McqDraft"),
            ("other", "OTHER", "embeddings"),
        ]
    ):
        record = {
            "id": f"2026010{index}",
            "at": f"2026-01-01T00:00:0{index}",
            "feature": feature,
            "subCall": sub,
            "operation": operation,
            "runId": "run-1",
        }
        (directory / f"{record['id']}.json").write_text(
            json.dumps(record), encoding="utf-8"
        )

    rows = {row["operation"]: row for row in list_calls(log_settings)}

    assert rows["embeddings"]["feature"] == "assignment_generation"
    assert rows["embeddings"]["subCall"] == "EMBED"
