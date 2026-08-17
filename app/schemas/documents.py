"""Document job and internal processing contracts."""

from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import APIModel
from app.schemas.jobs import BaseJobMessage, JobType


class DocumentProcessJob(BaseJobMessage):
    job_type: Literal[JobType.DOCUMENT_PROCESS] = JobType.DOCUMENT_PROCESS
    document_id: UUID
    s3_key: str = Field(min_length=1)
    metadata: dict[str, str] = Field(default_factory=dict)


class DocumentSummarizationJob(BaseJobMessage):
    job_type: Literal[JobType.DOCUMENT_SUMMARIZE] = JobType.DOCUMENT_SUMMARIZE
    document_id: UUID


class ParsedParagraph(APIModel):
    text: str
    page_number: int | None = None
    role: str | None = None


class ParsedDocument(APIModel):
    paragraphs: list[ParsedParagraph] = Field(default_factory=list)


class LoadedDocument(APIModel):
    document_id: UUID
    content: str
    metadata: dict[str, str] = Field(default_factory=dict)


class DocumentChunk(APIModel):
    chunk_id: UUID
    document_id: UUID
    text: str
    embedding: list[float] | None = None
    metadata: dict[str, str] = Field(default_factory=dict)


class VectorSearchResult(APIModel):
    chunk: DocumentChunk
    score: float


class DocumentSummary(APIModel):
    document_id: UUID
    summary: str
