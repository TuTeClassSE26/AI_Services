"""FastAPI entry point for the synchronous AI API runtime."""

from fastapi import FastAPI

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging

settings = get_settings()
configure_logging(settings.app_env)

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
)
app.include_router(api_router, prefix="/api/v1")
