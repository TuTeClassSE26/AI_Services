"""Unit tests for DOCX OOXML extraction and OMML-to-LaTeX conversion."""

from __future__ import annotations

import io
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest
from app.core.config import get_settings
from app.core.exceptions import PermanentJobError
from app.schemas.exam_imports import BlockType, CandidateSource, SourceDocumentType
from app.services.exam_import.docx_extractor import DocxExtractor
from app.services.exam_import.omml_converter import omml_to_latex
from app.services.exam_import_stages import PreviewDocument, SourceDocument

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
_FIXTURE_DIR = Path(__file__).resolve().parents[3] / "fixtures" / "exam_import"
_FIXTURE_DOCX = _FIXTURE_DIR / "sample_omml.docx"
_FIXTURE_FORMULA_IMAGE_DOCX = _FIXTURE_DIR / "sample_formula_image.docx"


def _preview(page_count: int = 1) -> PreviewDocument:
    return PreviewDocument(pdf_content=b"%PDF-1.4 preview", page_count=page_count)


def _source(
    content: bytes, source_type: SourceDocumentType = SourceDocumentType.DOCX
) -> SourceDocument:
    return SourceDocument(content, source_type, "exam.docx")


def _docx_zip(document_xml: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", document_xml)
        archive.writestr("[Content_Types].xml", "<Types></Types>")
    return buffer.getvalue()


def _document(body_inner: str) -> str:
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<w:document xmlns:w="{_W}" xmlns:m="{_M}" xmlns:wp="{_WP}">'
        f"<w:body>{body_inner}</w:body></w:document>"
    )


def _omml_fraction() -> str:
    return (
        f'<m:oMath xmlns:m="{_M}">'
        "<m:f><m:num><m:r><m:t>a</m:t></m:r></m:num>"
        "<m:den><m:r><m:t>b</m:t></m:r></m:den></m:f>"
        "</m:oMath>"
    )


def _sample_exam_docx() -> bytes:
    drawing = (
        '<w:drawing><wp:inline><wp:docPr name="Picture" descr="Hinh 1"/>'
        "</wp:inline></w:drawing>"
    )
    body = (
        f"<w:p><w:r><w:t>Cau 1. Tinh</w:t></w:r>{_omml_fraction()}</w:p>"
        f"<w:tbl><w:tr><w:tc><w:p><w:r><w:t>A</w:t></w:r></w:p></w:tc>"
        f"<w:tc><w:p><w:r><w:t>B</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
        f"<w:p><w:r>{drawing}</w:r></w:p>"
        f"<w:p><w:r><w:t>Cau 2. Ket thuc</w:t></w:r></w:p>"
    )
    return _docx_zip(_document(body))


@pytest.mark.asyncio
async def test_sample_formula_image_fixture_extracts_image() -> None:
    extractor = DocxExtractor()
    result = await extractor.extract(
        _source(_FIXTURE_FORMULA_IMAGE_DOCX.read_bytes()),
        _preview(),
    )
    image = next(block for block in result.blocks if block.kind == BlockType.IMAGE)
    assert image.candidate is not None
    assert image.candidate.value == "formula image"
    assert any(block.kind == BlockType.TEXT for block in result.blocks)


@pytest.mark.asyncio
async def test_sample_omml_fixture_extracts_formula() -> None:
    extractor = DocxExtractor()
    result = await extractor.extract(_source(_FIXTURE_DOCX.read_bytes()), _preview())
    formula = next(block for block in result.blocks if block.kind == BlockType.FORMULA)
    assert formula.candidate is not None
    assert formula.candidate.source == CandidateSource.OMML
    assert formula.candidate.value == r"\frac{a}{b}"


@pytest.mark.asyncio
async def test_valid_docx_extracts_text_table_image_and_omml() -> None:
    extractor = DocxExtractor()
    result = await extractor.extract(_source(_sample_exam_docx()), _preview())

    kinds = [block.kind for block in result.blocks]
    assert BlockType.TEXT in kinds
    assert BlockType.FORMULA in kinds
    assert BlockType.TABLE in kinds
    assert BlockType.IMAGE in kinds
    assert all(block.page_number == 1 for block in result.blocks)
    assert all(block.bbox is None for block in result.blocks)
    assert all(block.source_id.startswith("docx-") for block in result.blocks)

    formula = next(block for block in result.blocks if block.kind == BlockType.FORMULA)
    assert formula.candidate is not None
    assert formula.candidate.source == CandidateSource.OMML
    assert r"\frac" in formula.candidate.value
    assert "a" in formula.candidate.value
    assert "b" in formula.candidate.value

    table = next(block for block in result.blocks if block.kind == BlockType.TABLE)
    assert table.text is not None
    assert "A" in table.text
    assert "B" in table.text

    image = next(block for block in result.blocks if block.kind == BlockType.IMAGE)
    assert image.candidate is not None
    assert image.candidate.value == "Hinh 1"


@pytest.mark.asyncio
async def test_pdf_source_is_permanent(caplog: pytest.LogCaptureFixture) -> None:
    extractor = DocxExtractor()
    with caplog.at_level("ERROR"):
        with pytest.raises(PermanentJobError, match="DOCX"):
            await extractor.extract(
                _source(b"%PDF", SourceDocumentType.PDF), _preview()
            )
    assert "invalid_source_type" in caplog.text


@pytest.mark.asyncio
async def test_corrupt_zip_is_permanent(caplog: pytest.LogCaptureFixture) -> None:
    extractor = DocxExtractor()
    with caplog.at_level("ERROR"):
        with pytest.raises(PermanentJobError, match="valid Office Open XML"):
            await extractor.extract(_source(b"not-a-docx"), _preview())
    assert "invalid_ooxml_package" in caplog.text


@pytest.mark.asyncio
async def test_missing_document_xml_is_permanent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/styles.xml", "<style/>")
    extractor = DocxExtractor()
    with caplog.at_level("ERROR"):
        with pytest.raises(PermanentJobError, match="document.xml"):
            await extractor.extract(_source(buffer.getvalue()), _preview())
    assert "missing_document_xml" in caplog.text


@pytest.mark.asyncio
async def test_empty_body_is_permanent(caplog: pytest.LogCaptureFixture) -> None:
    extractor = DocxExtractor()
    content = _docx_zip(_document(""))
    with caplog.at_level("ERROR"):
        with pytest.raises(PermanentJobError, match="no usable blocks"):
            await extractor.extract(_source(content), _preview())
    assert "empty_body" in caplog.text


@pytest.mark.asyncio
async def test_empty_source_and_preview_are_permanent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    extractor = DocxExtractor()
    with caplog.at_level("ERROR"):
        with pytest.raises(PermanentJobError):
            await extractor.extract(_source(b""), _preview())
    assert "empty_source" in caplog.text
    caplog.clear()
    with caplog.at_level("ERROR"):
        with pytest.raises(PermanentJobError):
            await extractor.extract(
                _source(_sample_exam_docx()),
                PreviewDocument(pdf_content=b"", page_count=0),
            )
    assert "empty_preview" in caplog.text


@pytest.mark.asyncio
async def test_invalid_omml_keeps_formula_block_without_fake_latex(
    caplog: pytest.LogCaptureFixture,
) -> None:
    body = f'<w:p><m:oMath xmlns:m="{_M}"></m:oMath></w:p>'
    extractor = DocxExtractor()
    with caplog.at_level("WARNING"):
        result = await extractor.extract(
            _source(_docx_zip(_document(body))), _preview()
        )

    formula = result.blocks[0]
    assert formula.kind == BlockType.FORMULA
    assert formula.candidate is None
    assert "could not be converted" in caplog.text


@pytest.mark.asyncio
async def test_malformed_document_xml_is_permanent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    extractor = DocxExtractor()
    with caplog.at_level("ERROR"):
        with pytest.raises(PermanentJobError, match="well-formed"):
            await extractor.extract(_source(_docx_zip("<w:document>")), _preview())
    assert "malformed_document_xml" in caplog.text


@pytest.mark.asyncio
async def test_page_number_does_not_exceed_preview_count() -> None:
    extractor = DocxExtractor()
    result = await extractor.extract(
        _source(_sample_exam_docx()), _preview(page_count=1)
    )
    assert all(block.page_number <= 1 for block in result.blocks)


def test_omml_converter_supports_fraction_sub_sup_and_root() -> None:
    fraction = ET.fromstring(_omml_fraction())
    assert omml_to_latex(fraction) == r"\frac{a}{b}"

    sub = ET.fromstring(
        f'<m:oMath xmlns:m="{_M}"><m:sSub>'
        "<m:e><m:r><m:t>x</m:t></m:r></m:e>"
        "<m:sub><m:r><m:t>i</m:t></m:r></m:sub>"
        "</m:sSub></m:oMath>"
    )
    assert omml_to_latex(sub) == r"{x}_{i}"

    rad = ET.fromstring(
        f'<m:oMath xmlns:m="{_M}"><m:rad>'
        "<m:e><m:r><m:t>2</m:t></m:r></m:e>"
        "</m:rad></m:oMath>"
    )
    assert omml_to_latex(rad) == r"\sqrt{2}"


def test_omml_converter_returns_none_for_empty_math() -> None:
    empty = ET.fromstring(f'<m:oMath xmlns:m="{_M}"></m:oMath>')
    assert omml_to_latex(empty) is None


def test_omml_converter_returns_none_for_unsupported_or_incomplete_math() -> None:
    matrix = ET.fromstring(
        f'<m:oMath xmlns:m="{_M}">'
        "<m:m><m:mr><m:e><m:r><m:t>x</m:t></m:r></m:e></m:mr></m:m>"
        "</m:oMath>"
    )
    assert omml_to_latex(matrix) is None

    incomplete = ET.fromstring(
        f'<m:oMath xmlns:m="{_M}">'
        "<m:f><m:num><m:r><m:t>a</m:t></m:r></m:num></m:f>"
        "</m:oMath>"
    )
    assert omml_to_latex(incomplete) is None


@pytest.mark.asyncio
async def test_encrypted_zip_docx_is_permanent(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    original_getinfo = zipfile.ZipFile.getinfo

    def getinfo(self: zipfile.ZipFile, name: str) -> zipfile.ZipInfo:
        info = original_getinfo(self, name)
        if name == "word/document.xml":
            info.flag_bits |= 0x1
        return info

    monkeypatch.setattr(zipfile.ZipFile, "getinfo", getinfo)
    extractor = DocxExtractor()
    with caplog.at_level("ERROR"):
        with pytest.raises(PermanentJobError, match="password-protected"):
            await extractor.extract(_source(_sample_exam_docx()), _preview())
    assert "encrypted_docx" in caplog.text


@pytest.mark.asyncio
async def test_ole_encrypted_docx_is_permanent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    ole = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 32
    extractor = DocxExtractor()
    with caplog.at_level("ERROR"):
        with pytest.raises(PermanentJobError, match="password-protected"):
            await extractor.extract(_source(ole), _preview())
    assert "encrypted_docx" in caplog.text


@pytest.mark.asyncio
async def test_source_over_size_limit_is_permanent(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(get_settings(), "exam_import_docx_max_source_bytes", 8)
    extractor = DocxExtractor()
    with caplog.at_level("ERROR"):
        with pytest.raises(PermanentJobError, match="size limit"):
            await extractor.extract(_source(_sample_exam_docx()), _preview())
    assert "source_too_large" in caplog.text


@pytest.mark.asyncio
async def test_document_xml_over_size_limit_is_permanent(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(get_settings(), "exam_import_docx_max_document_xml_bytes", 32)
    extractor = DocxExtractor()
    with caplog.at_level("ERROR"):
        with pytest.raises(PermanentJobError, match="uncompressed size limit"):
            await extractor.extract(_source(_sample_exam_docx()), _preview())
    assert "document_xml_too_large" in caplog.text


@pytest.mark.asyncio
async def test_unsupported_omml_does_not_become_omml_candidate(
    caplog: pytest.LogCaptureFixture,
) -> None:
    body = (
        f'<w:p><m:oMath xmlns:m="{_M}">'
        "<m:eqArr><m:e><m:r><m:t>x</m:t></m:r></m:e></m:eqArr>"
        "</m:oMath></w:p>"
    )
    extractor = DocxExtractor()
    with caplog.at_level("WARNING"):
        result = await extractor.extract(
            _source(_docx_zip(_document(body))), _preview()
        )
    formula = result.blocks[0]
    assert formula.kind == BlockType.FORMULA
    assert formula.candidate is None
    assert "could not be converted" in caplog.text
