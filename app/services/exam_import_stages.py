"""Stable stage boundaries for the exam import pipeline.

Provider-specific implementations should live in separate modules and implement
these protocols. The pipeline must not depend directly on Azure, Pix2Tex,
Mathpix, or a specific LLM SDK.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import UUID

from pydantic import Field

from app.schemas.common import APIModel
from app.schemas.exam_imports import (
    BlockType,
    BoundingBox,
    Candidate,
    DocumentBlock,
    ExamImportRequested,
    ExamImportResult,
    ObjectStorageReference,
    ReviewIssue,
    SourceDocumentType,
    StructuredQuestion,
)


@dataclass(frozen=True, slots=True)
class SourceDocument:
    """Original source bytes and metadata; callers must preserve the original."""

    content: bytes
    source_type: SourceDocumentType
    file_name: str


@dataclass(frozen=True, slots=True)
class PreviewDocument:
    """Canonical preview bytes and page geometry used for highlighting."""

    pdf_content: bytes
    page_count: int
    page_images: tuple[bytes, ...] = ()


class ExtractedBlock(APIModel):
    """Provider-neutral output produced by a content extractor."""

    source_id: str = Field(min_length=1)
    page_number: int = Field(ge=1)
    kind: BlockType
    bbox: BoundingBox | None = None
    text: str | None = None
    candidate: Candidate | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RawExtraction:
    """Provider-neutral blocks and page metadata before normalization."""

    blocks: tuple[ExtractedBlock, ...]
    metadata: Mapping[str, Any] = field(default_factory=dict)


class FormulaCandidateAssignment(APIModel):
    """Formula candidates associated with one stable source block."""

    source_block_id: str = Field(min_length=1)
    candidate: Candidate


@dataclass(frozen=True, slots=True)
class StoredExamImportArtifacts:
    """Durable result and preview references produced by artifact storage."""

    result: ObjectStorageReference
    preview: ObjectStorageReference


class ExamSourceLoader(Protocol):
    """Contract for loading an immutable exam source from object storage."""

    async def load(self, job: ExamImportRequested) -> SourceDocument:
        """Load immutable source bytes and metadata; propagate typed storage failures."""
        ...


class PreviewGenerator(Protocol):
    """Contract for producing the canonical preview used by downstream geometry."""

    async def generate(self, source: SourceDocument) -> PreviewDocument:
        """Produce canonical preview bytes and page metadata from the source."""
        ...


class DocumentExtractor(Protocol):
    """Contract for mapping OCR output into provider-neutral blocks."""

    async def extract(
        self,
        source: SourceDocument,
        preview: PreviewDocument,
    ) -> RawExtraction:
        """Return extracted content while preserving source provenance."""
        ...


class FormulaExtractor(Protocol):
    """Contract for attaching formula candidates without dropping OCR alternatives."""

    async def extract(
        self,
        source: SourceDocument,
        preview: PreviewDocument,
        extraction: RawExtraction,
        formula_crops_by_source_id: Mapping[str, bytes] | None = None,
    ) -> list[FormulaCandidateAssignment]:
        """Return extracted content while preserving source provenance."""
        ...


class DocumentNormalizer(Protocol):
    """Contract for stable IDs, page geometry, and normalized document blocks."""

    async def normalize(
        self,
        extraction: RawExtraction,
        formula_candidates: list[FormulaCandidateAssignment],
    ) -> list[DocumentBlock]:
        """Normalize IDs, candidates, and coordinates without dropping uncertain content."""
        ...


class RiskEvaluator(Protocol):
    """Contract for detecting review risks in normalized blocks."""

    async def evaluate(self, blocks: list[DocumentBlock]) -> list[ReviewIssue]:
        """Return review issues detected in the normalized document blocks."""
        ...


class StructureResolver(Protocol):
    """Contract for resolving blocks into questions with source provenance."""

    async def resolve(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
        media_crops: list[Any] | None = None,
        job_id: UUID | None = None,
    ) -> list[StructuredQuestion]:
        """Resolve blocks into questions while preserving unresolved review issues."""
        ...


class PostValidator(Protocol):
    """Contract for detecting issues after question structure resolution."""

    async def validate(
        self,
        blocks: list[DocumentBlock],
        questions: list[StructuredQuestion],
    ) -> list[ReviewIssue]:
        """Return review issues for rule violations; preserve the source blocks."""
        ...


class ExamImportArtifactStore(Protocol):
    """Contract for persisting artifacts without changing the source object."""

    async def save(
        self,
        job: ExamImportRequested,
        preview: PreviewDocument,
        result: ExamImportResult,
        media_crops: list[Any] | None = None,
    ) -> StoredExamImportArtifacts:
        """Persist result and preview artifacts under the job identity; preserve the original."""
        ...
