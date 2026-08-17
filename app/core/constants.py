"""Stable application constants."""

from app.schemas.jobs import JobType

API_V1_PREFIX = "/api/v1"
SERVICE_NAME = "ai-services"

SUPPORTED_JOB_TYPES: tuple[JobType, ...] = tuple(JobType)
