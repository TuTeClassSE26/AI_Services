"""Unit tests for Azure+DOCX document extraction merge."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from app.clients.azure_document_client import (
    AzureLayoutPage,
    AzureLayoutRegion,
    AzureLayoutResult,
)
from app.clients.pix2tex_client import Pix2TexClient
from app.schemas.exam_imports import (
    BlockType,
    BoundingBox,
    Candidate,
    CandidateSource,
    DocumentBlock,
    SourceDocumentType,
)
from app.services.exam_import.azure_layout_extractor import AzureLayoutExtractor
from app.services.exam_import.document_normalizer import DefaultDocumentNormalizer
from app.services.exam_import.docx_extractor import DocxExtractor
from app.services.exam_import.exam_document_extractor import (
    EXTRA_CANDIDATES_METADATA_KEY,
    ExamImportDocumentExtractor,
)
from app.services.exam_import.formula_extractor import Pix2TexFormulaExtractor
from app.services.exam_import_stages import (
    ExtractedBlock,
    PreviewDocument,
    RawExtraction,
    SourceDocument,
)
from PIL import Image

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_FIXTURE_DIR = Path(__file__).resolve().parents[3] / "fixtures" / "exam_import"
_GOLDEN_PDF = _FIXTURE_DIR / "expected" / "kiet_document_blocks_pdf.json"


def _preview(*, page_count: int = 1) -> PreviewDocument:
    return PreviewDocument(
        pdf_content=b"%PDF-1.4 preview",
        page_count=page_count,
    )


def _bbox() -> BoundingBox:
    return BoundingBox(x=0.2, y=0.3, width=0.4, height=0.1)


def _azure_block(
    *,
    source_id: str,
    kind: BlockType,
    text: str,
    page_number: int = 1,
) -> ExtractedBlock:
    return ExtractedBlock(
        source_id=source_id,
        page_number=page_number,
        kind=kind,
        bbox=(
            _bbox()
            if kind != BlockType.TEXT
            else BoundingBox(x=0.1, y=0.1, width=0.8, height=0.05)
        ),
        text=text,
        candidate=Candidate(source=CandidateSource.AZURE, value=text, confidence=0.9),
    )


def _omml_fraction_xml() -> str:
    return (
        f'<m:oMath xmlns:m="{_M}">'
        "<m:f><m:num><m:r><m:t>a</m:t></m:r></m:num>"
        "<m:den><m:r><m:t>b</m:t></m:r></m:den></m:f>"
        "</m:oMath>"
    )


def _docx_with_omml(*, extra_omml: bool = False) -> bytes:
    extra = _omml_fraction_xml() if extra_omml else ""
    body = (
        f"<w:p><w:r><w:t>Cau 1. Tinh</w:t></w:r>{_omml_fraction_xml()}</w:p>"
        f"<w:p><w:r><w:t>Cau 2</w:t></w:r>{extra}</w:p>"
    )
    document = (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<w:document xmlns:w="{_W}" xmlns:m="{_M}">'
        f"<w:body>{body}</w:body></w:document>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", document)
        archive.writestr("[Content_Types].xml", "<Types></Types>")
    return buffer.getvalue()


def _page_png() -> bytes:
    image = Image.new("RGB", (80, 80), color=(255, 255, 255))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _layout_from_json(path: Path) -> AzureLayoutResult:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return AzureLayoutResult(
        pages=tuple(
            AzureLayoutPage(
                page_number=page["page_number"],
                width=page["width"],
                height=page["height"],
            )
            for page in payload["pages"]
        ),
        regions=tuple(
            AzureLayoutRegion(
                kind=region["kind"],
                page_number=region["page_number"],
                text=region["text"],
                polygon=tuple(region["polygon"]),
                confidence=region["confidence"],
            )
            for region in payload["regions"]
        ),
    )


def _project_blocks(blocks: list[DocumentBlock]) -> list[dict[str, object]]:
    projected: list[dict[str, object]] = []
    for block in blocks:
        bbox = block.bbox
        projected.append(
            {
                "sourceId": block.metadata["source_id"],
                "pageNumber": block.page_number,
                "blockType": block.block_type.value,
                "bbox": (
                    None
                    if bbox is None
                    else {
                        "x": round(bbox.x, 6),
                        "y": round(bbox.y, 6),
                        "width": round(bbox.width, 6),
                        "height": round(bbox.height, 6),
                    }
                ),
                "sources": [
                    (
                        candidate.source
                        if isinstance(candidate.source, str)
                        else candidate.source.value
                    )
                    for candidate in block.candidates
                ],
            }
        )
    return projected


@pytest.mark.asyncio
async def test_pdf_uses_azure_only() -> None:
    azure = AsyncMock()
    azure.extract.return_value = RawExtraction(
        blocks=(_azure_block(source_id="azure-1-0", kind=BlockType.TEXT, text="Hi"),)
    )
    docx = AsyncMock()
    extractor = ExamImportDocumentExtractor(azure=azure, docx=docx)
    source = SourceDocument(b"%PDF-1.4", SourceDocumentType.PDF, "exam.pdf")
    result = await extractor.extract(source, _preview())
    assert len(result.blocks) == 1
    docx.extract.assert_not_called()
    azure.extract.assert_awaited_once()


@pytest.mark.asyncio
async def test_docx_merges_omml_onto_azure_formula_bbox() -> None:
    azure = AsyncMock()
    azure.extract.return_value = RawExtraction(
        blocks=(
            _azure_block(source_id="azure-1-0", kind=BlockType.TEXT, text="Cau 1"),
            _azure_block(
                source_id="azure-1-1",
                kind=BlockType.FORMULA,
                text="wrong",
            ),
        )
    )
    extractor = ExamImportDocumentExtractor(azure=azure, docx=DocxExtractor())
    source = SourceDocument(_docx_with_omml(), SourceDocumentType.DOCX, "exam.docx")
    result = await extractor.extract(source, _preview())
    assert [block.kind for block in result.blocks] == [
        BlockType.TEXT,
        BlockType.FORMULA,
    ]
    formula = result.blocks[1]
    assert formula.bbox == _bbox()
    assert formula.candidate is not None
    assert formula.candidate.source == CandidateSource.OMML
    assert formula.candidate.value == r"\frac{a}{b}"
    extras = formula.metadata[EXTRA_CANDIDATES_METADATA_KEY]
    assert extras[0]["source"] == CandidateSource.AZURE
    assert extras[0]["value"] == "wrong"
    texts = [block.kind for block in result.blocks if block.kind == BlockType.TEXT]
    assert len(texts) == 1


@pytest.mark.asyncio
async def test_unmatched_omml_appended_without_bbox(
    caplog: pytest.LogCaptureFixture,
) -> None:
    azure = AsyncMock()
    azure.extract.return_value = RawExtraction(
        blocks=(
            _azure_block(
                source_id="azure-1-0",
                kind=BlockType.FORMULA,
                text="first",
            ),
        )
    )
    extractor = ExamImportDocumentExtractor(azure=azure, docx=DocxExtractor())
    source = SourceDocument(
        _docx_with_omml(extra_omml=True),
        SourceDocumentType.DOCX,
        "exam.docx",
    )
    with caplog.at_level("WARNING"):
        result = await extractor.extract(source, _preview(page_count=2))
    assert len(result.blocks) == 2
    leftover = result.blocks[1]
    assert leftover.kind == BlockType.FORMULA
    assert leftover.bbox is None
    assert leftover.page_number == 1
    assert "no Azure region" in caplog.text


@pytest.mark.asyncio
async def test_azure_formula_without_omml_keeps_azure_for_pix2tex() -> None:
    azure = AsyncMock()
    azure.extract.return_value = RawExtraction(
        blocks=(
            _azure_block(
                source_id="azure-1-0",
                kind=BlockType.FORMULA,
                text=r"x^2",
            ),
        )
    )
    docx = AsyncMock()
    docx.extract.return_value = RawExtraction(
        blocks=(
            ExtractedBlock(
                source_id="docx-0",
                page_number=1,
                kind=BlockType.TEXT,
                bbox=None,
                text="Cau 1",
                candidate=None,
            ),
        )
    )
    extractor = ExamImportDocumentExtractor(azure=azure, docx=docx)
    source = SourceDocument(b"docx", SourceDocumentType.DOCX, "exam.docx")
    result = await extractor.extract(source, _preview())
    formula = result.blocks[0]
    assert formula.candidate is not None
    assert formula.candidate.source == CandidateSource.AZURE
    assert EXTRA_CANDIDATES_METADATA_KEY not in formula.metadata


@pytest.mark.asyncio
async def test_merged_omml_then_normalize_orders_candidates() -> None:
    azure = AsyncMock()
    azure.extract.return_value = RawExtraction(
        blocks=(
            _azure_block(
                source_id="azure-1-0",
                kind=BlockType.FORMULA,
                text="azure-latex",
            ),
        )
    )
    extractor = ExamImportDocumentExtractor(azure=azure, docx=DocxExtractor())
    source = SourceDocument(_docx_with_omml(), SourceDocumentType.DOCX, "exam.docx")
    extraction = await extractor.extract(source, _preview())
    blocks = await DefaultDocumentNormalizer().normalize(extraction, [])
    sources = [candidate.source for candidate in blocks[0].candidates]
    assert sources == [CandidateSource.OMML, CandidateSource.AZURE]
    assert blocks[0].bbox == _bbox()


@pytest.mark.asyncio
async def test_azure_pix2tex_conflict_keeps_both_candidates() -> None:
    formula = _azure_block(
        source_id="azure-1-0",
        kind=BlockType.FORMULA,
        text=r"x^2",
    )
    azure = AsyncMock()
    azure.extract.return_value = RawExtraction(blocks=(formula,))
    extractor = ExamImportDocumentExtractor(azure=azure, docx=AsyncMock())
    source = SourceDocument(b"%PDF", SourceDocumentType.PDF, "exam.pdf")
    extraction = await extractor.extract(source, _preview())
    preview = PreviewDocument(
        pdf_content=b"%PDF-1.4 preview",
        page_count=1,
        page_images=(_page_png(),),
    )
    assignments = await Pix2TexFormulaExtractor(
        Pix2TexClient(recognizer=lambda _image: r"x^{2}+1")
    ).extract(source, preview, extraction)
    blocks = await DefaultDocumentNormalizer().normalize(extraction, assignments)
    sources = [candidate.source for candidate in blocks[0].candidates]
    values = [candidate.value for candidate in blocks[0].candidates]
    assert sources == [CandidateSource.AZURE, CandidateSource.PIX2TEX]
    assert r"x^2" in values
    assert r"x^{2}+1" in values


@pytest.mark.asyncio
async def test_golden_pdf_document_blocks_match_fixture() -> None:
    client = AsyncMock()
    client.analyze_layout.return_value = _layout_from_json(
        _FIXTURE_DIR / "azure_layout.json"
    )
    azure = AzureLayoutExtractor(client)
    extractor = ExamImportDocumentExtractor(azure=azure, docx=AsyncMock())
    source = SourceDocument(b"%PDF-1.4", SourceDocumentType.PDF, "exam.pdf")
    extraction = await extractor.extract(source, _preview(page_count=2))
    blocks = await DefaultDocumentNormalizer().normalize(extraction, [])
    projected = _project_blocks(blocks)
    expected = json.loads(_GOLDEN_PDF.read_text(encoding="utf-8"))
    assert projected == expected
    assert all(
        item["bbox"] is not None
        and 0 <= item["bbox"]["x"] <= 1
        and 0 <= item["bbox"]["y"] <= 1
        and item["bbox"]["width"] > 0
        and item["bbox"]["height"] > 0
        and item["bbox"]["x"] + item["bbox"]["width"] <= 1.000001
        and item["bbox"]["y"] + item["bbox"]["height"] <= 1.000001
        for item in projected
    )
    assert {item["pageNumber"] for item in projected} == {1, 2}
    assert "formula" in {item["blockType"] for item in projected}
    assert all(item["sources"] == ["azure"] for item in projected)
