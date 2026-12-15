"""Read AI call logs for the viewer, including the two older per-feature dumps.

Student insight calls are still written only by ``student_insight_debug`` (it
keeps the validated response too), so they are read from there.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from app.core import ai_log
from app.core.config import Settings
from app.services.student_insight_debug import resolve_debug_dir

_PIPELINES = ("assignment_generation", "exam_import")

_SUMMARY_KEYS = (
    "id",
    "at",
    "feature",
    "subCall",
    "provider",
    "operation",
    "model",
    "status",
    "error",
    "jobId",
    "runId",
    "trigger",
    "durationMs",
    "tokens",
    "costUsd",
)


def list_calls(settings: Settings, *, limit: int = 1000) -> list[dict[str, Any]]:
    """Newest-first call summaries from every enabled source."""
    rows = [
        {key: call.get(key) for key in _SUMMARY_KEYS}
        for call in _all_calls(settings, limit)
    ]
    rows.sort(key=lambda row: str(row["at"] or ""), reverse=True)
    return rows[:limit]


def load_call(settings: Settings, call_id: str) -> dict[str, Any] | None:
    """Return one full call, or None when the id is unknown."""
    # Ids are matched against loaded records, never turned into a path.
    return next((c for c in _all_calls(settings, 10_000) if c["id"] == call_id), None)


def _all_calls(settings: Settings, limit: int) -> list[dict[str, Any]]:
    calls = list(_read_sources(settings, limit))
    _reclassify_borrowed_calls(calls)
    return calls


def _reclassify_borrowed_calls(calls: list[dict[str, Any]]) -> None:
    """Move calls logged as "other" into the pipeline that ran them.

    Older files were written before embedding calls borrowed by a pipeline were
    attributed to it; the other calls of the same run say which pipeline it was.
    """
    owners: dict[str, set[str]] = {}
    for call in calls:
        if call["feature"] in _PIPELINES and call.get("runId"):
            owners.setdefault(call["runId"], set()).add(call["feature"])
    for call in calls:
        found = owners.get(call.get("runId") or "", set())
        if call["feature"] == "other" and len(found) == 1:
            call["feature"] = next(iter(found))
            call["subCall"] = "EMBED" if call["operation"] == "embeddings" else "OTHER"


def _read_sources(settings: Settings, limit: int) -> Iterator[dict[str, Any]]:
    logged_jobs: set[str] = set()
    if settings.ai_call_log_enabled:
        for _, data in _read_newest(ai_log.log_dir(), limit):
            if data.get("jobId"):
                logged_jobs.add(str(data["jobId"]))
            yield data
        yield from _assignment_calls(settings, limit, logged_jobs)
    if settings.student_assessment_debug:
        yield from _student_calls(settings, limit)


def _read_newest(directory: Path, limit: int) -> Iterator[tuple[Path, dict[str, Any]]]:
    if not directory.is_dir():
        return
    for path in sorted(directory.glob("*.json"), reverse=True)[:limit]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            yield path, data


def _student_calls(settings: Settings, limit: int) -> Iterator[dict[str, Any]]:
    for path, data in _read_newest(resolve_debug_dir(settings), limit):
        turns = data.get("llmTurns") or []
        # A run that made no model call (insufficient data) is still worth showing.
        for index, turn in enumerate(turns or [{}]):
            failed = bool(turn.get("error")) or data.get("status") == "FAILED"
            yield {
                "id": f"student-{path.stem}-{index}",
                "at": turn.get("at") or data.get("at"),
                "feature": "student_assessment",
                "subCall": data.get("purpose") or "OVERVIEW",
                "provider": "openai",
                "operation": data.get("targetRef") or "insight",
                "model": data.get("model"),
                "status": "FAILED" if failed else data.get("status") or "OK",
                "error": turn.get("error") or data.get("error"),
                "jobId": None,
                # Older dumps have no run id: the turns of one file are one run.
                "runId": data.get("runId") or f"student-{path.stem}",
                "trigger": data.get("trigger"),
                # The dump only times the whole run, so split it for single turns.
                "durationMs": data.get("durationMs") if len(turns) <= 1 else None,
                "tokens": {
                    "input": turn.get("inputTokens") or 0,
                    "output": turn.get("outputTokens") or 0,
                    "cached": turn.get("cachedTokens") or 0,
                    "reasoning": turn.get("reasoningTokens") or 0,
                },
                "costUsd": None,
                "input": {
                    "messages": turn.get("messages"),
                    "request": data.get("request"),
                },
                "output": {
                    "llmRaw": turn.get("llmRaw"),
                    "response": data.get("response"),
                },
            }


def _assignment_calls(
    settings: Settings, limit: int, logged_jobs: set[str]
) -> Iterator[dict[str, Any]]:
    directory = Path(settings.assignment_generation_debug_dir)
    if not directory.is_absolute():
        directory = Path.cwd() / directory
    for path, data in _read_newest(directory, limit):
        # Jobs recorded by the call logger would otherwise appear twice.
        if str(data.get("job_id")) in logged_jobs:
            continue
        for index, turn in enumerate(data.get("turns") or []):
            operation = str(turn.get("operation") or "")
            yield {
                "id": f"assignment-{path.stem}-{index}",
                "at": turn.get("at") or data.get("written_at"),
                "feature": "assignment_generation",
                "subCall": _assignment_sub_call(str(turn.get("phase")), operation),
                "provider": "openai",
                "operation": operation,
                "model": data.get("model"),
                "status": "OK",
                "error": None,
                "jobId": data.get("job_id"),
                "runId": data.get("job_id") or path.stem,
                "trigger": None,
                "durationMs": None,
                "tokens": {
                    "input": turn.get("input_tokens") or 0,
                    "output": turn.get("output_tokens") or 0,
                    "cached": 0,
                    "reasoning": 0,
                },
                "costUsd": None,
                "input": {
                    "system": turn.get("system"),
                    "user": turn.get("user"),
                },
                "output": turn.get("assistant"),
            }


def _assignment_sub_call(phase: str, operation: str) -> str:
    """Map an old trace's response model name (and phase) to a sub-call."""
    if "Independent" in operation:
        return "VERIFY"
    if "ReviewFix" in operation:
        return "REVIEW_FIX"
    if "Rubric" in operation:
        return "RUBRIC"
    if "figure" in phase:
        return "FIGURE"
    if "TrueFalse" in operation:
        return "TRUE_FALSE"
    if "Mcq" in operation:
        return "MCQ"
    return "ESSAY"
