"""FastAPI runtime and safe validation error handling."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.usage_middleware import ai_usage_headers
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.workers.composition import build_knowledge_base_service

logger = logging.getLogger(__name__)
settings = get_settings()
configure_logging(settings.app_env)


async def _sync_knowledge_base() -> None:
    """Embed new seed rubrics; a failure is logged and never stops the API."""
    try:
        kb_service = build_knowledge_base_service(settings)
        synced = await kb_service.sync_seed_rubrics()
        logger.info("Knowledge base startup sync finished, %d chunks upserted", synced)
    except Exception as e:
        logger.error("Failed to auto-sync knowledge base on startup: %s", e)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Execute startup and shutdown lifecycle hooks.

    The seed sync runs in the background: embedding thousands of new chunks
    takes minutes, longer than the deploy health check waits.
    """
    sync_task: asyncio.Task[None] | None = None
    if settings.knowledge_base_auto_sync_on_startup:
        logger.info("Auto-sync knowledge base on startup is ENABLED")
        sync_task = asyncio.create_task(_sync_knowledge_base())
    else:
        logger.info("Auto-sync knowledge base on startup is DISABLED")
    yield
    if sync_task is not None and not sync_task.done():
        sync_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await sync_task


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Return validation locations without logging or echoing submitted content."""
    errors = [
        {"loc": error["loc"], "type": error["type"], "msg": "Invalid input"}
        for error in exc.errors()
    ]
    logger.warning(
        "Request validation failed method=%s path=%s error_count=%d",
        request.method,
        request.url.path,
        len(errors),
    )
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": errors},
    )


app.middleware("http")(ai_usage_headers)

app.include_router(api_router, prefix="/api/v1")
