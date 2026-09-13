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
    content: bytes
    source_type: SourceDocumentType
    file_name: str


@dataclass(frozen=True, slots=True)
class PreviewDocument:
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
    blocks: tuple[ExtractedBlock, ...]
    metadata: Mapping[str, Any] = field(default_factory=dict)


class FormulaCandidateAssignment(APIModel):
    source_block_id: str = Field(min_length=1)
    candidate: Candidate


@dataclass(frozen=True, slots=True)
class StoredExamImportArtifacts:
    result: ObjectStorageReference
    preview: ObjectStorageReference


class ExamSourceLoader(Protocol):
    async def load(self, job: ExamImportRequested) -> SourceDocument: ...


class PreviewGenerator(Protocol):
    async def generate(self, source: SourceDocument) -> PreviewDocument: ...


class DocumentExtractor(Protocol):
    async def extract(
        self,
        source: SourceDocument,
        preview: PreviewDocument,
    ) -> RawExtraction: ...


class FormulaExtractor(Protocol):
    async def extract(
        self,
        source: SourceDocument,
        preview: PreviewDocument,
        extraction: RawExtraction,
        formula_crops_by_source_id: Mapping[str, bytes] | None = None,
    ) -> list[FormulaCandidateAssignment]: ...


class DocumentNormalizer(Protocol):
    async def normalize(
        self,
        extraction: RawExtraction,
        formula_candidates: list[FormulaCandidateAssignment],
    ) -> list[DocumentBlock]: ...


class RiskEvaluator(Protocol):
    async def evaluate(self, blocks: list[DocumentBlock]) -> list[ReviewIssue]: ...


class StructureResolver(Protocol):
    async def resolve(
        self,
        blocks: list[DocumentBlock],
        issues: list[ReviewIssue],
        media_crops: list[Any] | None = None,
        job_id: UUID | None = None,
    ) -> list[StructuredQuestion]: ...


class PostValidator(Protocol):
    async def validate(
        self,
        blocks: list[DocumentBlock],
        questions: list[StructuredQuestion],
    ) -> list[ReviewIssue]: ...


class ExamImportArtifactStore(Protocol):
    async def save(
        self,
        job: ExamImportRequested,
        preview: PreviewDocument,
        result: ExamImportResult,
        media_crops: list[Any] | None = None,
    ) -> StoredExamImportArtifacts: ...
