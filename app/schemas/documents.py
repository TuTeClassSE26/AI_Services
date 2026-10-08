"""Document job and internal processing contracts."""

from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import APIModel
from app.schemas.jobs import BaseJobMessage, JobType


class DocumentProcessJob(BaseJobMessage):
    """Queue command identifying a source document to extract and index."""

    job_type: Literal[JobType.DOCUMENT_PROCESS] = JobType.DOCUMENT_PROCESS
    document_id: UUID
    s3_key: str = Field(min_length=1)
    metadata: dict[str, str] = Field(default_factory=dict)


class DocumentSummarizationJob(BaseJobMessage):
    """Queue command identifying a document to summarize."""

    job_type: Literal[JobType.DOCUMENT_SUMMARIZE] = JobType.DOCUMENT_SUMMARIZE
    document_id: UUID


class ParsedParagraph(APIModel):
    """Extracted paragraph text and its source ordering."""

    text: str
    page_number: int | None = None
    role: str | None = None


class ParsedDocument(APIModel):
    """Ordered paragraphs produced by document parsing."""

    paragraphs: list[ParsedParagraph] = Field(default_factory=list)


class LoadedDocument(APIModel):
    """Source bytes and metadata loaded for retrieval processing."""

    document_id: UUID
    content: str
    metadata: dict[str, str] = Field(default_factory=dict)


class DocumentChunk(APIModel):
    """Document segment and metadata prepared for vector indexing."""

    chunk_id: UUID
    document_id: UUID
    text: str
    embedding: list[float] | None = None
    metadata: dict[str, str] = Field(default_factory=dict)


class VectorSearchResult(APIModel):
    """Retrieved document segment and its relevance score."""

    chunk: DocumentChunk
    score: float


class DocumentSummary(APIModel):
    """Generated summary associated with its source document."""

    document_id: UUID
    summary: str
