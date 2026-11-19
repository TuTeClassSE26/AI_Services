"""HTTP middleware that reports per-request OpenAI usage to the backend."""

from collections.abc import Awaitable, Callable

from fastapi import Request, Response

from app.core import usage_meter


async def ai_usage_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Meter the request and expose its usage so the backend can bill AI credits."""
    with usage_meter.metering() as meter:
        response = await call_next(request)
    if not meter.is_empty:
        for name, value in meter.to_headers().items():
            response.headers[name] = value
    return response
