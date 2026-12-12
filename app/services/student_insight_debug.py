"""JSON-on-disk debug log for student-assessment AI insight calls (no DB)."""

from __future__ import annotations

import json
import logging
import os
import re
import time
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core import ai_log, usage_meter
from app.core.config import Settings, get_settings
from app.schemas.student_insight import (
    AIInsightScope,
    ScopedInsightRequest,
    StructuredAIInsightsResponse,
)

logger = logging.getLogger(__name__)

PURPOSE_LABELS: dict[str, str] = {
    AIInsightScope.OVERVIEW.value: "Nhận xét tổng quan",
    AIInsightScope.KNOWLEDGE.value: "Đánh giá sâu chủ đề kiến thức",
    AIInsightScope.HIGHLIGHTS.value: "Nhận xét điểm mạnh / điểm cần cải thiện",
}

_active_session: ContextVar[StudentInsightDebugSession | None] = ContextVar(
    "student_insight_debug_session", default=None
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def resolve_debug_dir(settings: Settings | None = None) -> Path:
    """Return the debug directory, relative paths counted from the process cwd."""

    cfg = settings or get_settings()
    debug_dir = Path(cfg.student_assessment_debug_dir)
    if not debug_dir.is_absolute():
        debug_dir = Path.cwd() / debug_dir
    return debug_dir


def purpose_label(scope: str | AIInsightScope) -> str:
    """Return the Vietnamese label stored with a debug log for this scope."""

    key = scope.value if isinstance(scope, AIInsightScope) else str(scope)
    return PURPOSE_LABELS.get(key, key)


def _safe_dump(obj: Any) -> Any:
    if obj is None:
        return None
    if hasattr(obj, "model_dump"):
        return obj.model_dump(by_alias=True, mode="json")
    if isinstance(obj, dict):
        return {str(k): _safe_dump(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_safe_dump(v) for v in obj]
    if isinstance(obj, (str, int, float, bool)):
        return obj
    return str(obj)


def _message_content(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
            else:
                parts.append(str(item))
        return "\n".join(parts)
    return str(content)


class StudentInsightDebugSession:
    """Collect one generate() call (request + LLM turns + final response)."""

    def __init__(
        self,
        *,
        debug_dir: Path,
        request: ScopedInsightRequest,
        model: str,
    ) -> None:
        self.debug_dir = debug_dir
        self.model = model
        self.started_at = _utc_now()
        self._t0 = time.perf_counter()
        self.scope = request.scope.value
        self.target_ref = request.target_ref
        self.call_id = (
            f"{self.started_at.strftime('%Y%m%dT%H%M%S%f')[:-3]}Z"
            f"_{self.scope}_{uuid.uuid4().hex[:8]}"
        )
        self.request_payload = _safe_dump(request)
        self.turns: list[dict[str, Any]] = []
        self.response_payload: Any = None
        self.status: str | None = None
        self.error: str | None = None
        self._input_tokens = 0
        self._output_tokens = 0
        self._cached_tokens = 0
        self._reasoning_tokens = 0
        self._token = _active_session.set(self)

    @classmethod
    def maybe_start(
        cls,
        request: ScopedInsightRequest,
        *,
        model: str,
        settings: Settings | None = None,
    ) -> StudentInsightDebugSession | None:
        """Start a debug session when debug is enabled and this is not a pytest run."""

        # Pytest sets PYTEST_CURRENT_TEST. Skip process-default debug so unit
        # tests (mocked timeout / fallback) do not pollute debug/student_assessment.
        # Explicit settings=… (e.g. tmp_path in debug unit tests) still works.
        if settings is None and os.environ.get("PYTEST_CURRENT_TEST"):
            return None
        cfg = settings or get_settings()
        if not cfg.student_assessment_debug:
            return None
        return cls(
            debug_dir=resolve_debug_dir(cfg),
            request=request,
            model=model,
        )

    @classmethod
    def current(cls) -> StudentInsightDebugSession | None:
        """Return the debug session active in this context, if one was started."""

        return _active_session.get()

    def record_llm_turn(
        self,
        *,
        messages: list[Any],
        raw_output: Any = None,
        attempt: int | None = None,
        error: str | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cached_tokens: int = 0,
        reasoning_tokens: int = 0,
    ) -> None:
        """Append one model call, including token counts, to the open session."""

        packed_messages = []
        for message in messages:
            if isinstance(message, dict):
                role = str(message.get("role", ""))
                content = _message_content(message.get("content", ""))
            else:
                role = str(getattr(message, "role", ""))
                content = _message_content(getattr(message, "content", ""))
            packed_messages.append({"role": role, "content": content})
        in_tok = int(input_tokens or 0)
        out_tok = int(output_tokens or 0)
        cached_tok = int(cached_tokens or 0)
        reason_tok = int(reasoning_tokens or 0)
        turn: dict[str, Any] = {
            "at": _iso(_utc_now()),
            "attempt": attempt if attempt is not None else len(self.turns) + 1,
            "messages": packed_messages,
            "llmRaw": _safe_dump(raw_output),
            "inputTokens": in_tok,
            "outputTokens": out_tok,
            "cachedTokens": cached_tok,
            "reasoningTokens": reason_tok,
            "totalTokens": in_tok + out_tok,
        }
        if error:
            turn["error"] = error
        self.turns.append(turn)
        self._input_tokens += in_tok
        self._output_tokens += out_tok
        self._cached_tokens += cached_tok
        self._reasoning_tokens += reason_tok

    def finish(self, response: StructuredAIInsightsResponse) -> Path | None:
        """Store the final response and write the debug log."""

        self.response_payload = _safe_dump(response)
        self.status = (
            response.status.value
            if hasattr(response.status, "value")
            else str(response.status)
        )
        return self._flush()

    def fail(self, error: Exception | str) -> Path | None:
        """Store the error and write the debug log."""

        self.error = str(error)
        self.status = self.status or "FAILED"
        return self._flush()

    def close(self) -> None:
        """Clear this session from the active context."""

        try:
            _active_session.reset(self._token)
        except ValueError:
            _active_session.set(None)

    def _flush(self) -> Path | None:
        duration_ms = int((time.perf_counter() - self._t0) * 1000)
        meter = usage_meter.current_meter()
        document = {
            "id": self.call_id,
            "runId": meter.run_id if meter else None,
            "trigger": meter.trigger if meter else None,
            "at": _iso(self.started_at),
            "finishedAt": _iso(_utc_now()),
            "durationMs": duration_ms,
            "purpose": self.scope,
            "purposeLabel": purpose_label(self.scope),
            "targetRef": self.target_ref,
            "model": self.model,
            "status": self.status,
            "error": self.error,
            "request": self.request_payload,
            "llmTurns": self.turns,
            "response": self.response_payload,
            "totals": {
                "llmCalls": len(self.turns),
                "inputTokens": self._input_tokens,
                "outputTokens": self._output_tokens,
                "cachedTokens": self._cached_tokens,
                "reasoningTokens": self._reasoning_tokens,
                "totalTokens": self._input_tokens + self._output_tokens,
            },
        }
        try:
            self.debug_dir.mkdir(parents=True, exist_ok=True)
            path = self.debug_dir / f"{self.call_id}.json"
            path.write_text(
                json.dumps(document, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            logger.info(
                "Student insight debug dump written path=%s purpose=%s turns=%s",
                path,
                self.scope,
                len(self.turns),
            )
            ai_log.prune_old_logs(self.debug_dir)
            return path
        except Exception:
            logger.exception(
                "Failed to write student insight debug dump id=%s", self.call_id
            )
            return None


def list_debug_logs(
    *,
    settings: Settings | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Newest-first summaries for the debug viewer."""
    debug_dir = resolve_debug_dir(settings)
    if not debug_dir.exists():
        return []
    rows: list[dict[str, Any]] = []
    for path in debug_dir.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        rows.append(
            {
                "id": data.get("id") or path.stem,
                "at": data.get("at"),
                "finishedAt": data.get("finishedAt"),
                "durationMs": data.get("durationMs"),
                "purpose": data.get("purpose"),
                "purposeLabel": data.get("purposeLabel")
                or purpose_label(str(data.get("purpose") or "")),
                "targetRef": data.get("targetRef"),
                "model": data.get("model"),
                "status": data.get("status"),
                "error": data.get("error"),
                "llmCalls": (data.get("totals") or {}).get("llmCalls")
                or len(data.get("llmTurns") or []),
                "inputTokens": (data.get("totals") or {}).get("inputTokens"),
                "outputTokens": (data.get("totals") or {}).get("outputTokens"),
                "totalTokens": (data.get("totals") or {}).get("totalTokens"),
                "fileName": path.name,
            }
        )
    rows.sort(key=lambda r: str(r.get("at") or ""), reverse=True)
    return rows[: max(1, min(limit, 500))]


def load_debug_log(
    call_id: str,
    *,
    settings: Settings | None = None,
) -> dict[str, Any] | None:
    """Load one debug log by id, or return None when the file is missing."""

    debug_dir = resolve_debug_dir(settings)
    safe = re.sub(r"[^\w.\-]+", "_", (call_id or "").strip())
    if not safe:
        return None
    path = debug_dir / f"{safe}.json"
    if not path.is_file():
        # Allow lookup by stem without extension / partial match on purpose.
        matches = sorted(debug_dir.glob(f"{safe}*.json"), reverse=True)
        if not matches:
            return None
        path = matches[0]
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        logger.exception("Failed to read student insight debug log id=%s", call_id)
        return None
