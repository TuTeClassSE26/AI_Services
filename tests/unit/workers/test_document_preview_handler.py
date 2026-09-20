"""Unit tests for DOCX → PDF preview worker."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.core.exceptions import PermanentJobError
from app.schemas.document_previews import (
    DOCUMENT_PREVIEW_REQUESTED_ROUTING_KEY,
    DocumentPreviewRequested,
)
from app.schemas.jobs import JobType
from app.workers.handlers.document_preview_handler import DocumentPreviewHandler


def _command() -> DocumentPreviewRequested:
    return DocumentPreviewRequested(
        job_id=uuid4(),
        bucket="exams",
        source_key="imports/job/figures/notes.docx",
        preview_key="imports/job/figures/notes.preview.pdf",
    )


@pytest.mark.asyncio
async def test_handler_converts_docx_and_uploads_preview_pdf() -> None:
    storage = AsyncMock()
    storage.get_object.return_value = b"PK\x03\x04docx"
    generator = AsyncMock()
    generator.convert_docx_to_pdf_bytes.return_value = b"%PDF-preview"
    handler = DocumentPreviewHandler(storage, generator)

    await handler.handle(_command())

    storage.get_object.assert_awaited_once_with("imports/job/figures/notes.docx")
    generator.convert_docx_to_pdf_bytes.assert_awaited_once_with(b"PK\x03\x04docx")
    storage.put_bytes.assert_awaited_once_with(
        "imports/job/figures/notes.preview.pdf",
        b"%PDF-preview",
        "application/pdf",
    )


@pytest.mark.asyncio
async def test_handler_rejects_empty_source() -> None:
    storage = AsyncMock()
    storage.get_object.return_value = b""
    handler = DocumentPreviewHandler(storage, AsyncMock())

    with pytest.raises(PermanentJobError):
        await handler.handle(_command())


def test_document_preview_command_serializes_as_camel_case_json() -> None:
    job = _command()
    payload = job.model_dump(mode="json", by_alias=True)
    assert payload["schemaVersion"] == 1
    assert payload["jobType"] == JobType.DOCUMENT_PROCESS
    assert payload["sourceKey"] == "imports/job/figures/notes.docx"
    assert payload["previewKey"] == "imports/job/figures/notes.preview.pdf"
    assert DOCUMENT_PREVIEW_REQUESTED_ROUTING_KEY == "document.preview.requested.v1"
