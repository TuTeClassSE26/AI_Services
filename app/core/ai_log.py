"""One JSON file per AI provider call, grouped by feature and sub-call (no DB).

The feature and sub-call are read from the call stack, so services do not have to
pass labels down to the clients. The API and worker containers share the debug
volume, so one viewer shows the calls of both.
"""

from __future__ import annotations

import json
import logging
import sys
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core import usage_meter
from app.core.config import get_settings

logger = logging.getLogger(__name__)

_MAX_TEXT_CHARS = 20_000
_MAX_EMBED_SAMPLES = 5
_MAX_EMBED_SAMPLE_CHARS = 500
_PRUNE_EVERY_SECONDS = 3600
_last_prune: dict[Path, float] = {}

# feature key -> (label, {sub-call key: label}). The viewer lists them in this order.
CATALOG: dict[str, tuple[str, dict[str, str]]] = {
    "student_assessment": (
        "Đánh giá học sinh",
        {
            "OVERVIEW": "Nhận xét tổng quan",
            "KNOWLEDGE": "Đánh giá sâu chủ đề kiến thức",
            "HIGHLIGHTS": "Điểm mạnh / điểm cần cải thiện",
            "COGNITIVE": "Đánh giá theo mức độ nhận thức",
            "COMMENT": "Nhận xét bài đánh giá",
        },
    ),
    "assignment_generation": (
        "Sinh bài tập",
        {
            "MCQ": "Sinh câu trắc nghiệm",
            "TRUE_FALSE": "Sinh câu đúng / sai",
            "ESSAY": "Sinh câu tự luận",
            "FIGURE": "Sinh câu có hình",
            "RUBRIC": "Sinh rubric câu tự luận",
            "VERIFY": "Giải lại để kiểm chứng",
            "REVIEW_FIX": "Rà soát và sửa câu",
            "EMBED": "Embedding tìm rubric mẫu",
            "OTHER": "Khác",
        },
    ),
    "essay_grading": (
        "Chấm tự luận",
        {
            "ANSWER_OCR": "OCR bài làm học sinh",
            "DOCUMENT_OCR": "OCR file đáp án",
            "RUBRIC": "Sinh rubric",
            "BATCH_RUBRIC": "Sinh rubric theo lô",
            "ADJUDICATE": "Chấm từng bước",
            "RETRIEVAL_EMBED": "Embedding tìm rubric",
            "KB_EMBED": "Embedding lưu rubric",
        },
    ),
    "exam_import": (
        "Nhập đề thi",
        {
            "DOCUMENT_OCR": "OCR file đề",
            "CLASSIFY": "Phân loại câu đã cắt",
            "EXTRACT": "Tách cấu trúc câu hỏi",
            "EMBED": "Embedding",
            "OTHER": "Khác",
        },
    ),
    "question_edit": ("Sửa câu hỏi", {"EDIT": "Đề xuất chỉnh sửa"}),
    "learning_path": (
        "Lộ trình học",
        {
            "STAGE": "Sinh nội dung chặng",
            "RATIONALE": "Giải thích lộ trình",
            "HINT": "Sinh gợi ý",
        },
    ),
    "question_tagging": ("Gắn nhãn câu hỏi", {"TAG": "Gắn nhãn"}),
    "content_processing": (
        "Xử lý tài liệu",
        {"IMAGE_OCR": "OCR ảnh", "DOCUMENT_OCR": "OCR tài liệu"},
    ),
    "knowledge_base": ("Kho tri thức", {"INGEST_EMBED": "Embedding tài liệu"}),
    "other": ("Khác", {"OTHER": "Chưa phân loại"}),
}

# (module suffix, function prefix, feature, sub-call). First matching rule wins.
_RULES: tuple[tuple[str, str, str, str], ...] = (
    ("student_assessment_comment", "", "student_assessment", "COMMENT"),
    ("generators", "generate_mcq", "assignment_generation", "MCQ"),
    ("generators", "generate_true_false", "assignment_generation", "TRUE_FALSE"),
    ("generators", "generate_essay", "assignment_generation", "ESSAY"),
    ("figure_first", "", "assignment_generation", "FIGURE"),
    ("llm_independent_verifier", "", "assignment_generation", "VERIFY"),
    ("llm_review_fix", "", "assignment_generation", "REVIEW_FIX"),
    ("student_ocr_service", "", "essay_grading", "ANSWER_OCR"),
    ("rubric_generator", "", "essay_grading", "RUBRIC"),
    ("llm_adjudicator", "", "essay_grading", "ADJUDICATE"),
    ("retrieval_service", "", "essay_grading", "RETRIEVAL_EMBED"),
    ("knowledge_base_service", "", "essay_grading", "KB_EMBED"),
    ("llm_structure_resolver", "classify_cut", "exam_import", "CLASSIFY"),
    ("llm_structure_resolver", "", "exam_import", "EXTRACT"),
    ("question_editor", "", "question_edit", "EDIT"),
    ("learning_path_content", "_generate_stage", "learning_path", "STAGE"),
    ("learning_path_content", "_generate_rationale", "learning_path", "RATIONALE"),
    ("learning_path_extras", "", "learning_path", "HINT"),
    ("question_tagging", "", "question_tagging", "TAG"),
    ("image_processor", "", "content_processing", "IMAGE_OCR"),
    ("document_processor", "", "content_processing", "DOCUMENT_OCR"),
    ("mathpix_processor", "", "exam_import", "DOCUMENT_OCR"),
    ("knowledge_ingest_service", "", "knowledge_base", "INGEST_EMBED"),
)

# Pipelines that borrow another feature's service: the outer pipeline owns the call.
_PIPELINE_PACKAGES: tuple[tuple[str, str], ...] = (
    (".assignment_generation.", "assignment_generation"),
    (".exam_import.", "exam_import"),
)


@dataclass
class AICall:
    """The record of one provider call while it is running."""

    document: dict[str, Any]

    def add_usage(
        self,
        *,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cached_tokens: int = 0,
        reasoning_tokens: int = 0,
        cost_usd: float | None = None,
    ) -> None:
        """Add the tokens of one response (a retried call adds several)."""
        totals = self.document["tokens"]
        totals["input"] += input_tokens
        totals["output"] += output_tokens
        totals["cached"] += cached_tokens
        totals["reasoning"] += reasoning_tokens
        if cost_usd is not None:
            self.document["costUsd"] = (self.document["costUsd"] or 0.0) + cost_usd

    def set_output(self, value: Any) -> None:
        """Store what the provider returned."""
        self.document["output"] = _safe(value)


_current: ContextVar[AICall | None] = ContextVar("ai_log_call", default=None)


def current_call() -> AICall | None:
    """Return the call being recorded in this context, if any."""
    return _current.get()


def log_dir() -> Path:
    """Directory holding the call files; relative paths start at the process cwd."""
    path = Path(get_settings().ai_call_log_dir)
    return path if path.is_absolute() else Path.cwd() / path


def prune_old_logs(directory: Path) -> None:
    """Delete log files past the retention period, at most hourly per directory."""
    days = get_settings().ai_log_retention_days
    now = time.time()
    if days <= 0 or now - _last_prune.get(directory, 0.0) < _PRUNE_EVERY_SECONDS:
        return
    _last_prune[directory] = now
    for path in directory.glob("*.json"):
        try:
            if now - path.stat().st_mtime > days * 86_400:
                path.unlink()
        except OSError:
            # The API and the worker share the volume; the other may delete first.
            continue


def classify() -> tuple[str, str]:
    """Return (feature, sub-call) for the code that is calling the provider."""
    matches: list[tuple[str, str]] = []
    pipelines: list[str] = []
    frame = sys._getframe(1)
    while frame is not None:
        module = str(frame.f_globals.get("__name__", ""))
        function = frame.f_code.co_name
        if module.startswith("app.") and not module.startswith("app.clients."):
            pipelines.extend(
                feature for part, feature in _PIPELINE_PACKAGES if part in module
            )
            # Wrapper methods named like the client method say nothing about intent.
            if function != "create_structured_completion":
                name = module.rsplit(".", 1)[-1]
                for suffix, prefix, feature, sub in _RULES:
                    if name == suffix and function.startswith(prefix):
                        matches.append((feature, sub))
                        break
        frame = frame.f_back
    feature, sub = matches[0] if matches else ("other", "OTHER")
    if pipelines:
        owner = pipelines[-1]
        if owner != feature:
            feature = owner
            # A borrowed service's call stays under the pipeline that ran it.
            owned = CATALOG[owner][1]
            if sub not in owned:
                sub = "EMBED" if sub.endswith("_EMBED") else "OTHER"
    return feature, sub


@contextmanager
def capture(
    *,
    provider: str,
    operation: str,
    model: str,
    request: Any,
    owner: tuple[str, str] | None = None,
) -> Iterator[AICall | None]:
    """Record the enclosed provider call; yields ``None`` when logging is off."""
    if not get_settings().ai_call_log_enabled:
        yield None
        return

    feature, sub = owner or classify()
    meter = usage_meter.current_meter()
    started = datetime.now(UTC)
    call = AICall(
        {
            # Sortable by time, so the viewer can read only the newest files.
            "id": f"{started.strftime('%Y%m%dT%H%M%S%f')}_{uuid.uuid4().hex[:8]}",
            "at": started.isoformat(),
            "feature": feature,
            "subCall": sub,
            "provider": provider,
            "operation": operation,
            "model": model,
            "status": "OK",
            "error": None,
            "jobId": meter.job_id if meter else None,
            "runId": meter.run_id if meter else None,
            "trigger": meter.trigger if meter else None,
            "tokens": {"input": 0, "output": 0, "cached": 0, "reasoning": 0},
            "costUsd": None,
            "input": _safe(request),
            "output": None,
        }
    )
    token = _current.set(call)
    clock = time.perf_counter()
    try:
        yield call
    except BaseException as error:
        call.document["status"] = "FAILED"
        call.document["error"] = f"{type(error).__name__}: {error}"[:_MAX_TEXT_CHARS]
        raise
    finally:
        _current.reset(token)
        call.document["durationMs"] = int((time.perf_counter() - clock) * 1000)
        _write(call.document)


def embedding_request(texts: list[str]) -> dict[str, Any]:
    """Summarize an embedding batch instead of storing every text."""
    return {
        "textCount": len(texts),
        "samples": [t[:_MAX_EMBED_SAMPLE_CHARS] for t in texts[:_MAX_EMBED_SAMPLES]],
    }


def vector_summary(vectors: list[list[float]]) -> dict[str, int]:
    """Describe returned vectors without storing them."""
    return {"vectors": len(vectors), "dimension": len(vectors[0]) if vectors else 0}


def _write(document: dict[str, Any]) -> None:
    try:
        directory = log_dir()
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{document['id']}.json").write_text(
            json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        prune_old_logs(directory)
    except Exception:
        logger.exception("Failed to write AI call log id=%s", document.get("id"))


def _safe(value: Any) -> Any:
    """Make a value JSON-ready, dropping inline file data and capping long text."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        if value.startswith("data:") and ";base64," in value[:100]:
            return f"[{value[5 : value.index(';')]} base64, {len(value)} ký tự]"
        if len(value) > _MAX_TEXT_CHARS:
            return value[:_MAX_TEXT_CHARS] + "\n…[đã cắt bớt]…"
        return value
    if isinstance(value, bytes):
        return f"[{len(value)} bytes]"
    if hasattr(value, "model_dump"):
        return _safe(value.model_dump(by_alias=True, mode="json"))
    if isinstance(value, dict):
        return {str(key): _safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe(item) for item in value]
    return _safe(str(value))
