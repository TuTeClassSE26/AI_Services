"""Contracts for DOCX → PDF preview conversion jobs."""

from typing import Literal

from app.schemas.jobs import BaseJobMessage, JobType

DOCUMENT_PREVIEW_REQUESTED_ROUTING_KEY = "document.preview.requested.v1"
DOCUMENT_PREVIEW_COMPLETED_ROUTING_KEY = "document.preview.completed.v1"
DOCUMENT_PREVIEW_FAILED_ROUTING_KEY = "document.preview.failed.v1"


class DocumentPreviewRequested(BaseJobMessage):
    """Backend → AI command. Convert a DOCX object to a sibling preview PDF."""

    job_type: Literal[JobType.DOCUMENT_PROCESS] = JobType.DOCUMENT_PROCESS
    bucket: str
    source_key: str
    preview_key: str
