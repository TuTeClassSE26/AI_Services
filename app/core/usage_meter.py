"""Per-request / per-job OpenAI usage meter.

The backend charges teachers AI credits from the usage reported here. Every
OpenAI call made while a meter is active (HTTP request or RabbitMQ job) adds
its tokens and estimated USD cost; the totals travel back to the backend as
HTTP response headers or as RabbitMQ headers on terminal job events.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

HEADER_INPUT_TOKENS = "x-ai-input-tokens"
HEADER_OUTPUT_TOKENS = "x-ai-output-tokens"
HEADER_CACHED_TOKENS = "x-ai-cached-tokens"
HEADER_COST_USD = "x-ai-cost-usd"
HEADER_UNPRICED_TOKENS = "x-ai-unpriced-tokens"
HEADER_JOB_ID = "x-ai-job-id"
# AMQP message id of the backend command (its outbox id): the key the backend bills against.
HEADER_REQUEST_ID = "x-ai-request-id"

_USAGE_HEADERS = (
    HEADER_INPUT_TOKENS,
    HEADER_OUTPUT_TOKENS,
    HEADER_CACHED_TOKENS,
    HEADER_COST_USD,
    HEADER_UNPRICED_TOKENS,
)


@dataclass(slots=True)
class UsageMeter:
    """Running totals for one unit of billable work."""

    job_id: str | None = None
    request_id: str | None = None
    # One user action: AI call logs group by it. ``trigger`` says what started it.
    run_id: str | None = None
    trigger: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float = 0.0
    # Tokens from models missing in the price table; the backend bills them by count.
    unpriced_tokens: int = 0

    def add(
        self,
        *,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int = 0,
        cost_usd: float | None,
    ) -> None:
        """Add one response; cost ``None`` means the model has no known price."""
        self.input_tokens += max(0, input_tokens)
        self.output_tokens += max(0, output_tokens)
        self.cached_tokens += max(0, cached_tokens)
        if cost_usd is None:
            self.unpriced_tokens += max(0, input_tokens) + max(0, output_tokens)
        else:
            self.cost_usd += max(0.0, cost_usd)

    def add_cost(self, cost_usd: float) -> None:
        """Add a per-request charge of a non-OpenAI vendor (e.g. Mathpix OCR)."""
        self.cost_usd += max(0.0, cost_usd)

    @property
    def is_empty(self) -> bool:
        """True when neither tokens nor vendor cost were recorded."""
        return self.input_tokens == 0 and self.output_tokens == 0 and self.cost_usd <= 0

    def to_headers(self) -> dict[str, str]:
        """Serialize totals as HTTP / AMQP header values."""
        headers = {
            HEADER_INPUT_TOKENS: str(self.input_tokens),
            HEADER_OUTPUT_TOKENS: str(self.output_tokens),
            HEADER_CACHED_TOKENS: str(self.cached_tokens),
            HEADER_COST_USD: f"{self.cost_usd:.8f}",
            HEADER_UNPRICED_TOKENS: str(self.unpriced_tokens),
        }
        if self.job_id:
            headers[HEADER_JOB_ID] = self.job_id
        if self.request_id:
            headers[HEADER_REQUEST_ID] = self.request_id
        return headers

    @classmethod
    def from_headers(
        cls,
        headers: Mapping[str, Any] | None,
        job_id: str | None = None,
        request_id: str | None = None,
    ) -> UsageMeter:
        """Rebuild totals carried on a retried message (missing or bad values count as 0)."""
        meter = cls(job_id=job_id, request_id=request_id)
        if not headers or HEADER_INPUT_TOKENS not in headers:
            return meter
        meter.input_tokens = _int(headers.get(HEADER_INPUT_TOKENS))
        meter.output_tokens = _int(headers.get(HEADER_OUTPUT_TOKENS))
        meter.cached_tokens = _int(headers.get(HEADER_CACHED_TOKENS))
        meter.unpriced_tokens = _int(headers.get(HEADER_UNPRICED_TOKENS))
        meter.cost_usd = _float(headers.get(HEADER_COST_USD))
        return meter


_current: ContextVar[UsageMeter | None] = ContextVar("ai_usage_meter", default=None)


def current_meter() -> UsageMeter | None:
    """Return the meter active in this context, if any."""
    return _current.get()


@contextmanager
def metering(meter: UsageMeter | None = None) -> Iterator[UsageMeter]:
    """Activate ``meter`` (or a fresh one) for the enclosed OpenAI calls."""
    active = meter or UsageMeter()
    token = _current.set(active)
    try:
        yield active
    finally:
        _current.reset(token)


def record_usage(
    *,
    input_tokens: int,
    output_tokens: int,
    cached_tokens: int = 0,
    cost_usd: float | None,
) -> None:
    """Add one OpenAI response to the active meter; no-op outside metered work."""
    meter = _current.get()
    if meter is not None:
        meter.add(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_tokens=cached_tokens,
            cost_usd=cost_usd,
        )


def record_vendor_cost(cost_usd: float) -> None:
    """Add a non-token vendor charge to the active meter; no-op outside metered work."""
    meter = _current.get()
    if meter is not None and cost_usd > 0:
        meter.add_cost(cost_usd)


def strip_usage_headers(headers: Mapping[str, Any] | None) -> dict[str, Any]:
    """Drop usage headers so they can be rewritten with fresh totals."""
    return {
        k: v
        for k, v in (headers or {}).items()
        if k not in _USAGE_HEADERS and k not in (HEADER_JOB_ID, HEADER_REQUEST_ID)
    }


def _int(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _float(value: Any) -> float:
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return 0.0
