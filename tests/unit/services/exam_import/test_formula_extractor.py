"""Unit tests for Pix2Tex formula extraction without a real model."""

from __future__ import annotations

import base64
import io
import time
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from app.clients.pix2tex_client import Pix2TexClient
from app.core.config import get_settings
from app.core.exceptions import PermanentJobError, RetryableJobError
from app.schemas.exam_imports import (
    BlockType,
    BoundingBox,
    Candidate,
    CandidateSource,
    SourceDocumentType,
)
from app.services.exam_import.document_normalizer import DefaultDocumentNormalizer
from app.services.exam_import.formula_extractor import Pix2TexFormulaExtractor
from app.services.exam_import_stages import (
    ExtractedBlock,
    PreviewDocument,
    RawExtraction,
    SourceDocument,
)
from PIL import Image

_MIN_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQ"
    "AAAABJRU5ErkJggg=="
)
_FORMULA_PAGE_PNG = (
    Path(__file__).resolve().parents[3]
    / "fixtures"
    / "exam_import"
    / "formula_page.png"
)
_DEFAULT_FORMULA_BBOX = BoundingBox(x=0.1, y=0.1, width=0.2, height=0.1)


def _page_png(*, width: int = 100, height: int = 100) -> bytes:
    image = Image.new("RGB", (width, height), color=(255, 255, 255))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _source() -> SourceDocument:
    return SourceDocument(b"%PDF-1.4 fake", SourceDocumentType.PDF, "exam.pdf")


def _preview(
    *,
    page_images: tuple[bytes, ...] = (),
    pdf_content: bytes = b"",
) -> PreviewDocument:
    return PreviewDocument(
        pdf_content=pdf_content,
        page_count=max(len(page_images), 1),
        page_images=page_images,
    )


def _formula_block(
    *,
    source_id: str = "azure-1-0",
    candidate: Candidate | None = None,
    bbox: BoundingBox | None = _DEFAULT_FORMULA_BBOX,
) -> ExtractedBlock:
    return ExtractedBlock(
        source_id=source_id,
        page_number=1,
        kind=BlockType.FORMULA,
        bbox=bbox,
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
        _preview(page_images=(_page_png(),)),
        extraction,
    )

    assert len(assignments) == 1
    assert assignments[0].source_block_id == "azure-1-0"
    assert assignments[0].candidate.source == CandidateSource.PIX2TEX
    assert assignments[0].candidate.value == r"\frac{a}{b}"


@pytest.mark.asyncio
async def test_formula_page_png_fixture_gets_pix2tex_candidate() -> None:
    page_png = _FORMULA_PAGE_PNG.read_bytes()
    client = Pix2TexClient(recognizer=lambda _image: r"\frac{a}{b}")
    extractor = Pix2TexFormulaExtractor(client)
    assignments = await extractor.extract(
        _source(),
        _preview(page_images=(page_png,)),
        RawExtraction(blocks=(_formula_block(),)),
    )

    assert len(assignments) == 1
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
    assert "missing image" in caplog.text


@pytest.mark.asyncio
async def test_missing_bbox_does_not_fall_back_to_full_page(
    caplog: pytest.LogCaptureFixture,
) -> None:
    recognizer = Mock(return_value=r"x")
    extractor = Pix2TexFormulaExtractor(Pix2TexClient(recognizer=recognizer))
    with caplog.at_level("WARNING"):
        assignments = await extractor.extract(
            _source(),
            _preview(page_images=(_page_png(),)),
            RawExtraction(blocks=(_formula_block(bbox=None),)),
        )
    assert assignments == []
    recognizer.assert_not_called()
    assert "missing bbox" in caplog.text


@pytest.mark.asyncio
async def test_crop_is_smaller_than_page_image() -> None:
    captured: list[bytes] = []

    def _capture(image: bytes) -> str:
        captured.append(image)
        return r"x"

    page = _page_png(width=200, height=200)
    extractor = Pix2TexFormulaExtractor(Pix2TexClient(recognizer=_capture))
    await extractor.extract(
        _source(),
        _preview(page_images=(page,)),
        RawExtraction(blocks=(_formula_block(),)),
    )
    assert len(captured) == 1
    assert len(captured[0]) < len(page)


@pytest.mark.asyncio
async def test_two_formulas_on_same_page_send_different_crops() -> None:
    captured: list[bytes] = []

    def _capture(image: bytes) -> str:
        captured.append(image)
        return r"x"

    page = _page_png(width=200, height=200)
    extractor = Pix2TexFormulaExtractor(Pix2TexClient(recognizer=_capture))
    left = _formula_block(
        source_id="azure-1-0",
        bbox=BoundingBox(x=0.05, y=0.05, width=0.2, height=0.15),
    )
    right = _formula_block(
        source_id="azure-1-1",
        bbox=BoundingBox(x=0.6, y=0.55, width=0.3, height=0.25),
    )
    await extractor.extract(
        _source(),
        _preview(page_images=(page,)),
        RawExtraction(blocks=(left, right)),
    )
    assert len(captured) == 2
    assert captured[0] != captured[1]


@pytest.mark.asyncio
async def test_empty_latex_does_not_create_assignment(
    caplog: pytest.LogCaptureFixture,
) -> None:
    extractor = Pix2TexFormulaExtractor(Pix2TexClient(recognizer=lambda _image: "  "))
    with caplog.at_level("WARNING"):
        assignments = await extractor.extract(
            _source(),
            _preview(page_images=(_page_png(),)),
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
            _preview(page_images=(_page_png(),)),
            RawExtraction(blocks=(_formula_block(),)),
        )


@pytest.mark.asyncio
async def test_unconfigured_recognizer_is_permanent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    extractor = Pix2TexFormulaExtractor(Pix2TexClient(recognizer=None))
    with caplog.at_level("ERROR"):
        with pytest.raises(PermanentJobError, match="not configured"):
            await extractor.extract(
                _source(),
                _preview(page_images=(_page_png(),)),
                RawExtraction(blocks=(_formula_block(),)),
            )
    assert "not_configured" in caplog.text


@pytest.mark.asyncio
async def test_tiny_crop_is_skipped(caplog: pytest.LogCaptureFixture) -> None:
    recognizer = Mock(return_value=r"x")
    extractor = Pix2TexFormulaExtractor(Pix2TexClient(recognizer=recognizer))
    tiny_bbox = BoundingBox(x=0.0, y=0.0, width=0.01, height=0.01)
    with caplog.at_level("WARNING"):
        assignments = await extractor.extract(
            _source(),
            _preview(page_images=(_page_png(width=100, height=100),)),
            RawExtraction(blocks=(_formula_block(bbox=tiny_bbox),)),
        )
    assert assignments == []
    recognizer.assert_not_called()
    assert "tiny crop" in caplog.text


@pytest.mark.asyncio
async def test_weak_azure_small_crop_is_skipped(
    caplog: pytest.LogCaptureFixture,
) -> None:
    recognizer = Mock(return_value=r"x")
    extractor = Pix2TexFormulaExtractor(Pix2TexClient(recognizer=recognizer))
    block = _formula_block(
        candidate=Candidate(
            source=CandidateSource.AZURE, value="[formula]", confidence=0.1
        ),
        bbox=BoundingBox(x=0.08, y=0.08, width=0.08, height=0.08),
    )
    with caplog.at_level("WARNING"):
        assignments = await extractor.extract(
            _source(),
            _preview(page_images=(_page_png(width=100, height=100),)),
            RawExtraction(blocks=(block,)),
        )
    assert assignments == []
    recognizer.assert_not_called()
    assert "weak azure" in caplog.text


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


def _block(
    kind: BlockType,
    *,
    source_id: str = "docx-1",
    text: str = "Hinh 1",
) -> ExtractedBlock:
    return ExtractedBlock(
        source_id=source_id,
        page_number=1,
        kind=kind,
        bbox=None,
        text=text,
        candidate=Candidate(source="docx", value=text),
    )


@pytest.mark.asyncio
async def test_docx_image_and_table_are_not_sent_to_pix2tex() -> None:
    recognizer = Mock(return_value=r"\frac{a}{b}")
    extractor = Pix2TexFormulaExtractor(Pix2TexClient(recognizer=recognizer))
    assignments = await extractor.extract(
        SourceDocument(b"docx", SourceDocumentType.DOCX, "exam.docx"),
        _preview(page_images=(_MIN_PNG,)),
        RawExtraction(
            blocks=(
                _block(BlockType.IMAGE, source_id="docx-image"),
                _block(BlockType.TABLE, source_id="docx-table", text="Bang 1"),
            )
        ),
    )
    assert assignments == []
    recognizer.assert_not_called()


@pytest.mark.asyncio
async def test_oversized_crop_is_skipped(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(get_settings(), "exam_import_pix2tex_max_image_bytes", 8)
    recognizer = Mock(return_value=r"x")
    extractor = Pix2TexFormulaExtractor(Pix2TexClient(recognizer=recognizer))
    with caplog.at_level("ERROR"):
        assignments = await extractor.extract(
            _source(),
            _preview(page_images=(_page_png(),)),
            RawExtraction(blocks=(_formula_block(),)),
        )
    assert assignments == []
    recognizer.assert_not_called()
    assert "too large" in caplog.text


@pytest.mark.asyncio
async def test_page_image_count_mismatch_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    extractor = Pix2TexFormulaExtractor(Pix2TexClient(recognizer=lambda _image: r"x"))
    preview = PreviewDocument(
        pdf_content=b"%PDF-1.4 preview",
        page_count=2,
        page_images=(_MIN_PNG,),
    )
    with caplog.at_level("WARNING"):
        await extractor.extract(
            _source(),
            preview,
            RawExtraction(blocks=(_formula_block(),)),
        )
    assert "does not match page_count" in caplog.text


@pytest.mark.asyncio
async def test_extractor_then_normalizer_keeps_azure_and_pix2tex() -> None:
    azure = Candidate(source=CandidateSource.AZURE, value="[formula]", confidence=0.2)
    block = _formula_block(candidate=azure)
    assignments = await Pix2TexFormulaExtractor(
        Pix2TexClient(recognizer=lambda _image: r"2+2")
    ).extract(
        _source(),
        _preview(page_images=(_page_png(width=200, height=200),)),
        RawExtraction(blocks=(block,)),
    )
    documents = await DefaultDocumentNormalizer().normalize(
        RawExtraction(blocks=(block,)),
        assignments,
    )
    sources = [candidate.source for candidate in documents[0].candidates]
    assert sources == [CandidateSource.PIX2TEX, CandidateSource.AZURE]
    assert documents[0].candidates[0].value == r"2+2"
