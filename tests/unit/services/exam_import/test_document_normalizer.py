"""Unit tests for RawExtraction to DocumentBlock normalization."""

from __future__ import annotations

from uuid import UUID

import pytest
from app.core.exceptions import PermanentJobError
from app.schemas.exam_imports import (
    BlockType,
    BoundingBox,
    Candidate,
    CandidateSource,
)
from app.services.exam_import.document_normalizer import DefaultDocumentNormalizer
from app.services.exam_import_stages import (
    ExtractedBlock,
    FormulaCandidateAssignment,
    RawExtraction,
)


def _bbox() -> BoundingBox:
    return BoundingBox(x=0.1, y=0.2, width=0.3, height=0.4)


def _text_block() -> ExtractedBlock:
    return ExtractedBlock(
        source_id="azure-1-0",
        page_number=1,
        kind=BlockType.TEXT,
        bbox=_bbox(),
        text="Cau 1. Tinh",
        candidate=Candidate(source=CandidateSource.AZURE, value="Cau 1. Tinh"),
        metadata={"origin": "azure"},
    )


def _formula_block(*, confidence: float = 0.2) -> ExtractedBlock:
    return ExtractedBlock(
        source_id="azure-1-1",
        page_number=1,
        kind=BlockType.FORMULA,
        bbox=_bbox(),
        text="2+2",
        candidate=Candidate(
            source=CandidateSource.AZURE,
            value="2+2",
            confidence=confidence,
        ),
    )


@pytest.mark.asyncio
async def test_normalizer_merges_azure_and_pix2tex_without_dropping_conflict() -> None:
    pix2tex = FormulaCandidateAssignment(
        source_block_id="azure-1-1",
        candidate=Candidate(source=CandidateSource.PIX2TEX, value=r"2+2=4"),
    )
    normalizer = DefaultDocumentNormalizer()
    blocks = await normalizer.normalize(
        RawExtraction(blocks=(_text_block(), _formula_block(confidence=0.21))),
        [pix2tex],
    )

    assert len(blocks) == 2
    text, formula = blocks
    assert text.block_type == BlockType.TEXT
    assert text.bbox == _bbox()
    assert text.metadata["source_id"] == "azure-1-0"
    assert formula.block_type == BlockType.FORMULA
    sources = [candidate.source for candidate in formula.candidates]
    assert CandidateSource.AZURE in sources
    assert CandidateSource.PIX2TEX in sources
    assert formula.candidates[0].confidence == 0.21


@pytest.mark.asyncio
async def test_block_id_is_deterministic() -> None:
    normalizer = DefaultDocumentNormalizer()
    first = await normalizer.normalize(RawExtraction(blocks=(_text_block(),)), [])
    second = await normalizer.normalize(RawExtraction(blocks=(_text_block(),)), [])
    expected = first[0].block_id
    assert first[0].block_id == second[0].block_id == expected
    assert isinstance(first[0].block_id, UUID)


@pytest.mark.asyncio
async def test_empty_extraction_is_permanent() -> None:
    normalizer = DefaultDocumentNormalizer()
    with pytest.raises(PermanentJobError, match="empty extraction"):
        await normalizer.normalize(RawExtraction(blocks=()), [])


@pytest.mark.asyncio
async def test_unknown_assignment_is_ignored(caplog: pytest.LogCaptureFixture) -> None:
    assignment = FormulaCandidateAssignment(
        source_block_id="missing",
        candidate=Candidate(source=CandidateSource.PIX2TEX, value=r"x"),
    )
    normalizer = DefaultDocumentNormalizer()
    with caplog.at_level("WARNING"):
        blocks = await normalizer.normalize(
            RawExtraction(blocks=(_text_block(),)),
            [assignment],
        )
    assert len(blocks[0].candidates) == 1
    assert "unknown source_id" in caplog.text


@pytest.mark.asyncio
async def test_omml_candidate_is_kept_when_no_pix2tex() -> None:
    omml = ExtractedBlock(
        source_id="docx-0",
        page_number=1,
        kind=BlockType.FORMULA,
        bbox=None,
        text=r"\frac{a}{b}",
        candidate=Candidate(source=CandidateSource.OMML, value=r"\frac{a}{b}"),
    )
    blocks = await DefaultDocumentNormalizer().normalize(
        RawExtraction(blocks=(omml,)),
        [],
    )
    assert blocks[0].bbox is None
    assert blocks[0].candidates[0].source == CandidateSource.OMML


@pytest.mark.asyncio
async def test_omml_and_pix2tex_candidates_are_both_kept() -> None:
    omml = ExtractedBlock(
        source_id="docx-0",
        page_number=1,
        kind=BlockType.FORMULA,
        bbox=_bbox(),
        text=r"\frac{a}{b}",
        candidate=Candidate(source=CandidateSource.OMML, value=r"\frac{a}{b}"),
    )
    pix2tex = FormulaCandidateAssignment(
        source_block_id="docx-0",
        candidate=Candidate(source=CandidateSource.PIX2TEX, value=r"\frac{a}{c}"),
    )
    blocks = await DefaultDocumentNormalizer().normalize(
        RawExtraction(blocks=(omml,)),
        [pix2tex],
    )
    sources = [candidate.source for candidate in blocks[0].candidates]
    values = [candidate.value for candidate in blocks[0].candidates]
    assert sources == [CandidateSource.OMML, CandidateSource.PIX2TEX]
    assert r"\frac{a}{b}" in values
    assert r"\frac{a}{c}" in values


@pytest.mark.asyncio
async def test_metadata_extra_candidates_precede_pix2tex() -> None:
    azure = Candidate(source=CandidateSource.AZURE, value="2+2", confidence=0.4)
    omml = Candidate(source=CandidateSource.OMML, value=r"2+2")
    block = ExtractedBlock(
        source_id="azure-1-1",
        page_number=1,
        kind=BlockType.FORMULA,
        bbox=_bbox(),
        text=r"2+2",
        candidate=omml,
        metadata={"extra_candidates": [azure.model_dump(mode="json")]},
    )
    pix2tex = FormulaCandidateAssignment(
        source_block_id="azure-1-1",
        candidate=Candidate(source=CandidateSource.PIX2TEX, value=r"2+3"),
    )
    blocks = await DefaultDocumentNormalizer().normalize(
        RawExtraction(blocks=(block,)),
        [pix2tex],
    )
    sources = [candidate.source for candidate in blocks[0].candidates]
    assert sources == [
        CandidateSource.OMML,
        CandidateSource.AZURE,
        CandidateSource.PIX2TEX,
    ]
    assert "extra_candidates" not in blocks[0].metadata
    assert blocks[0].metadata["source_id"] == "azure-1-1"
