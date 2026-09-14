"""Top-level router for API version 1."""

from fastapi import APIRouter

from app.api.v1 import analysis, chat, content_processing, health

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(chat.router, prefix="/chat", tags=["chat"])
api_router.include_router(analysis.router, prefix="/analysis", tags=["analysis"])
api_router.include_router(
    content_processing.router,
    prefix="/content-processing",
    tags=["content-processing"],
)
