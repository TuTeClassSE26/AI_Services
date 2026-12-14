"""HTTP middleware that reports per-request OpenAI usage to the backend."""

from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import Request, Response

from app.core import usage_meter

# A caller that needs several requests for one user action sends the same id on each.
HEADER_RUN_ID = "x-ai-run-id"


async def ai_usage_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Meter the request and expose its usage so the backend can bill AI credits."""
    meter = usage_meter.UsageMeter(
        run_id=request.headers.get(HEADER_RUN_ID, "")[:100] or uuid4().hex,
        trigger=f"{request.method} {request.url.path}",
    )
    with usage_meter.metering(meter):
        response = await call_next(request)
    if not meter.is_empty:
        for name, value in meter.to_headers().items():
            response.headers[name] = value
    return response
