"""Unit tests for Pix2Tex formula extraction without a real model."""

from __future__ import annotations

import base64
import time
from unittest.mock import AsyncMock, Mock

import pytest
from app.clients.pix2tex_client import Pix2TexClient
from app.core.exceptions import PermanentJobError, RetryableJobError
from app.schemas.exam_imports import (
    BlockType,
    BoundingBox,
    Candidate,
    CandidateSource,
    SourceDocumentType,
)
from app.services.exam_import.formula_extractor import Pix2TexFormulaExtractor
from app.services.exam_import_stages import (
    ExtractedBlock,
    PreviewDocument,
    RawExtraction,
    SourceDocument,
)

_MIN_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQ"
    "AAAABJRU5ErkJggg=="
)


def _source() -> SourceDocument:
    return SourceDocument(b"%PDF-1.4 fake", SourceDocumentType.PDF, "exam.pdf")


def _preview(*, page_images: tuple[bytes, ...] = ()) -> PreviewDocument:
    return PreviewDocument(
        pdf_content=b"%PDF-1.4 preview",
        page_count=max(len(page_images), 1),
        page_images=page_images,
    )


def _formula_block(
    *,
    source_id: str = "azure-1-0",
    candidate: Candidate | None = None,
) -> ExtractedBlock:
    return ExtractedBlock(
        source_id=source_id,
        page_number=1,
        kind=BlockType.FORMULA,
        bbox=BoundingBox(x=0.1, y=0.1, width=0.2, height=0.1),
        text="2+2",
        candidate=candidate,
    )


@pytest.mark.asyncio
async def test_azure_formula_with_page_image_gets_pix2tex() -> None:
    client = Pix2TexClient(recognizer=lambda _image: r"\frac{a}{b}")
    extractor = Pix2TexFormulaExtractor(client)
    extraction = RawExtraction(blocks=(_formula_block(),))

    assignments = await extractor.extract(
        _source(),
        _preview(page_images=(_MIN_PNG,)),
        extraction,
    )

    assert len(assignments) == 1
    assert assignments[0].source_block_id == "azure-1-0"
    assert assignments[0].candidate.source == CandidateSource.PIX2TEX
    assert assignments[0].candidate.value == r"\frac{a}{b}"


@pytest.mark.asyncio
async def test_omml_formula_does_not_call_recognizer() -> None:
    recognizer = Mock(return_value=r"\frac{a}{b}")
    extractor = Pix2TexFormulaExtractor(Pix2TexClient(recognizer=recognizer))
    block = _formula_block(
        source_id="docx-0",
        candidate=Candidate(source=CandidateSource.OMML, value=r"\frac{a}{b}"),
    )

    assignments = await extractor.extract(
        _source(),
        _preview(page_images=(_MIN_PNG,)),
        RawExtraction(blocks=(block,)),
    )

    assert assignments == []
    recognizer.assert_not_called()


@pytest.mark.asyncio
async def test_missing_page_image_skips_without_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    recognizer = Mock(return_value=r"x")
    extractor = Pix2TexFormulaExtractor(Pix2TexClient(recognizer=recognizer))

    with caplog.at_level("WARNING"):
        assignments = await extractor.extract(
            _source(),
            _preview(),
            RawExtraction(blocks=(_formula_block(),)),
        )

    assert assignments == []
    recognizer.assert_not_called()
    assert "missing page image" in caplog.text


@pytest.mark.asyncio
async def test_empty_latex_does_not_create_assignment(
    caplog: pytest.LogCaptureFixture,
) -> None:
    extractor = Pix2TexFormulaExtractor(Pix2TexClient(recognizer=lambda _image: "  "))
    with caplog.at_level("WARNING"):
        assignments = await extractor.extract(
            _source(),
            _preview(page_images=(_MIN_PNG,)),
            RawExtraction(blocks=(_formula_block(),)),
        )
    assert assignments == []
    assert "empty LaTeX" in caplog.text


@pytest.mark.asyncio
async def test_pix2tex_timeout_is_retryable() -> None:
    def _slow(_image: bytes) -> str:
        time.sleep(0.2)
        return r"x"

    extractor = Pix2TexFormulaExtractor(
        Pix2TexClient(recognizer=_slow, timeout_seconds=0.01)
    )
    with pytest.raises(RetryableJobError, match="timed out"):
        await extractor.extract(
            _source(),
            _preview(page_images=(_MIN_PNG,)),
            RawExtraction(blocks=(_formula_block(),)),
        )


@pytest.mark.asyncio
async def test_unconfigured_recognizer_is_permanent() -> None:
    extractor = Pix2TexFormulaExtractor(Pix2TexClient(recognizer=None))
    with pytest.raises(PermanentJobError, match="not configured"):
        await extractor.extract(
            _source(),
            _preview(page_images=(_MIN_PNG,)),
            RawExtraction(blocks=(_formula_block(),)),
        )


@pytest.mark.asyncio
async def test_text_blocks_are_ignored() -> None:
    client = AsyncMock()
    extractor = Pix2TexFormulaExtractor(client)
    text = ExtractedBlock(
        source_id="azure-1-1",
        page_number=1,
        kind=BlockType.TEXT,
        bbox=None,
        text="Cau 1",
        candidate=None,
    )
    assignments = await extractor.extract(
        _source(),
        _preview(page_images=(_MIN_PNG,)),
        RawExtraction(blocks=(text,)),
    )
    assert assignments == []
    client.recognize.assert_not_called()
