"""Optional per-job JSON dump of assignment-generation LLM turns and final questions."""

from __future__ import annotations

import json
import logging
import re
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel

from app.core import ai_log
from app.core.config import Settings

logger = logging.getLogger(__name__)

_DEFAULT_MAX_CHARS = 12_000
_trace_phase: ContextVar[str | None] = ContextVar(
    "assignment_gen_trace_phase", default=None
)
_trace_sequence: ContextVar[int | None] = ContextVar(
    "assignment_gen_trace_sequence", default=None
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _truncate(text: str, max_chars: int = _DEFAULT_MAX_CHARS) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 20] + "\n…[truncated]…"


def _message_text(content: object) -> str:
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


def _safe_job_filename(job_id: Any) -> str:
    # job_id may be uuid.UUID from messaging schemas — never call .strip() on it.
    text = "" if job_id is None else str(job_id)
    cleaned = re.sub(r"[^\w.\-]+", "_", text.strip()) or "job"
    return cleaned[:120]


@dataclass
class AssignmentGenDebugTrace:
    """Collect LLM turns and write one JSON file when flushed."""

    job_id: str
    model: str
    debug_dir: Path
    enabled: bool = True
    turns: list[dict[str, Any]] = field(default_factory=list)
    final_questions: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    _input_tokens: int = 0
    _output_tokens: int = 0

    @classmethod
    def maybe_create(
        cls,
        settings: Settings,
        *,
        job_id: Any,
    ) -> AssignmentGenDebugTrace | None:
        """Create a trace recorder when debug tracing is enabled."""
        if not settings.assignment_generation_debug:
            return None
        debug_dir = Path(settings.assignment_generation_debug_dir)
        if not debug_dir.is_absolute():
            debug_dir = Path.cwd() / debug_dir
        return cls(
            job_id=str(job_id),
            model=settings.openai_chat_model,
            debug_dir=debug_dir,
            enabled=True,
        )

    def record_turn(
        self,
        *,
        phase: str,
        messages: list[dict[str, object]],
        response: BaseModel | None = None,
        sequence: int | None = None,
        operation: str | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        extra: dict[str, Any] | None = None,
    ) -> None:
        """Record one model exchange in the debug trace."""
        if not self.enabled:
            return
        system = ""
        user = ""
        for message in messages:
            role = str(message.get("role", ""))
            text = _truncate(_message_text(message.get("content", "")))
            if role == "system" and not system:
                system = text
            elif role == "user":
                user = text
        turn: dict[str, Any] = {
            "at": _utc_now(),
            "phase": phase,
            "operation": operation or phase,
            "sequence": sequence,
            "system": system,
            "user": user,
            "assistant": (
                _truncate(response.model_dump_json(by_alias=True))
                if response is not None
                else None
            ),
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        }
        if extra:
            turn["extra"] = extra
        self.turns.append(turn)
        self._input_tokens += input_tokens
        self._output_tokens += output_tokens

    def set_final_questions(self, questions: list[Any]) -> None:
        """Attach the final questions to the debug trace."""
        payload: list[dict[str, Any]] = []
        for question in questions:
            if hasattr(question, "model_dump"):
                payload.append(question.model_dump(by_alias=True, mode="json"))
            else:
                payload.append({"repr": str(question)})
        self.final_questions = payload

    def set_error(self, error: Exception | str) -> None:
        """Attach a terminal error to the debug trace."""
        self.error = str(error)

    def flush(self) -> Path | None:
        """Persist the collected debug trace."""
        if not self.enabled:
            return None
        try:
            self.debug_dir.mkdir(parents=True, exist_ok=True)
            path = self.debug_dir / f"{_safe_job_filename(self.job_id)}.json"
            document = {
                "job_id": self.job_id,
                "model": self.model,
                "written_at": _utc_now(),
                "error": self.error,
                "turns": self.turns,
                "final_questions": self.final_questions,
                "totals": {
                    "llm_calls": len(self.turns),
                    "input_tokens": self._input_tokens,
                    "output_tokens": self._output_tokens,
                },
            }
            path.write_text(
                json.dumps(document, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            logger.info(
                "Assignment generation debug dump written path=%s turns=%s",
                path,
                len(self.turns),
            )
            ai_log.prune_old_logs(self.debug_dir)
            return path
        except Exception:
            logger.exception(
                "Failed to write assignment generation debug dump job_id=%s",
                self.job_id,
            )
            return None


class StructuredLLM(Protocol):
    """Protocol for model calls returning structured responses."""

    async def create_structured_completion(
        self,
        messages: list[dict[str, object]],
        response_model: type[BaseModel],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> BaseModel:
        """Request a completion parsed into the specified response model."""
        ...


class TracingStructuredLLM:
    """Wrap a structured LLM and append each call to a debug trace."""

    def __init__(
        self,
        inner: StructuredLLM,
        trace: AssignmentGenDebugTrace,
        *,
        default_phase: str = "llm",
    ) -> None:
        self._inner = inner
        self._trace = trace
        self._default_phase = default_phase
        _trace_phase.set(default_phase)
        _trace_sequence.set(None)

    @property
    def phase(self) -> str:
        """Phase label for the current task, not a value shared across tasks."""
        value = _trace_phase.get()
        return self._default_phase if value is None else value

    @phase.setter
    def phase(self, value: str) -> None:
        _trace_phase.set(value)

    @property
    def sequence(self) -> int | None:
        """Slot sequence for the current task."""
        return _trace_sequence.get()

    @sequence.setter
    def sequence(self, value: int | None) -> None:
        _trace_sequence.set(value)

    async def create_structured_completion(
        self,
        messages: list[dict[str, object]],
        response_model: type[BaseModel],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> BaseModel:
        """Request a completion parsed into the specified response model."""
        result = await self._inner.create_structured_completion(
            messages,
            response_model,
            model=model,
            temperature=temperature,
        )
        self._trace.record_turn(
            phase=self.phase,
            operation=response_model.__name__,
            sequence=self.sequence,
            messages=messages,
            response=result,
        )
        return result
