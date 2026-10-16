"""Unit tests for Mathpix layout extraction and no-op formula OCR."""

from __future__ import annotations

import json
from io import BytesIO
from unittest.mock import AsyncMock
from zipfile import ZipFile

import pytest
from app.clients.mathpix_client import (
    MathpixDocumentResult,
    MathpixFigure,
    parse_lines_json,
)
from app.core.exceptions import PermanentJobError
from app.schemas.exam_imports import BlockType, CandidateSource, SourceDocumentType
from app.services.exam_import.mathpix_layout_extractor import MathpixLayoutExtractor
from app.services.exam_import.noop_formula_extractor import NoOpFormulaExtractor
from app.services.exam_import_stages import (
    PreviewDocument,
    RawExtraction,
    SourceDocument,
)


def _lines_json() -> bytes:
    return json.dumps(
        {
            "pages": [
                {
                    "page": 1,
                    "page_width": 100,
                    "page_height": 200,
                    "lines": [
                        {
                            "id": "t1",
                            "type": "paragraph",
                            "text": "Câu 1. Cho hàm số",
                            "text_display": "Câu 1. Cho hàm số",
                            "region": {
                                "top_left_x": 10,
                                "top_left_y": 20,
                                "width": 50,
                                "height": 10,
                            },
                            "confidence_rate": 0.95,
                        },
                        {
                            "id": "f1",
                            "type": "math",
                            "text": "x^2",
                            "text_display": "$x^2$",
                            "cnt": [[10, 40], [30, 40], [30, 50], [10, 50]],
                            "confidence_rate": 0.99,
                        },
                        {
                            "id": "img1",
                            "type": "diagram",
                            "text": "",
                            "text_display": "![](fig_001.png)",
                            "region": {
                                "top_left_x": 10,
                                "top_left_y": 80,
                                "width": 40,
                                "height": 40,
                            },
                        },
                        {
                            "id": "m2",
                            "type": "math",
                            "text": "y=f(x)",
                            "text_display": "\\(y=f(x)\\)",
                            "cnt": [[10, 130], [40, 130], [40, 140], [10, 140]],
                        },
                        {
                            "id": "tbl",
                            "type": "table",
                            "text": "| A | B |\n| --- | --- |\n| 1 | 2 |",
                            "text_display": "| A | B |\n| --- | --- |\n| 1 | 2 |",
                            "region": {
                                "top_left_x": 10,
                                "top_left_y": 150,
                                "width": 80,
                                "height": 20,
                            },
                        },
                    ],
                }
            ]
        }
    ).encode("utf-8")


def _result() -> MathpixDocumentResult:
    pages = parse_lines_json(_lines_json())
    return MathpixDocumentResult(
        pdf_id="pdf-1",
        mmd="Câu 1",
        lines_json=_lines_json(),
        mmd_zip=b"PK",
        pages=pages,
        figures=(
            MathpixFigure(
                filename="fig_001.png",
                content=b"png",
                content_type="image/png",
            ),
            MathpixFigure(
                filename="extra.jpg",
                content=b"jpg",
                content_type="image/jpeg",
            ),
        ),
    )


@pytest.mark.asyncio
async def test_mathpix_extractor_maps_types_and_normalized_bbox() -> None:
    processor = AsyncMock()
    processor.process = AsyncMock(return_value=_result())
    extractor = MathpixLayoutExtractor(processor)
    source = SourceDocument(b"%PDF", SourceDocumentType.PDF, "exam.pdf")
    preview = PreviewDocument(pdf_content=b"%PDF", page_count=1, page_images=(b"png",))

    extraction = await extractor.extract(source, preview)

    kinds = [block.kind for block in extraction.blocks]
    assert kinds == [
        BlockType.TEXT,
        BlockType.FORMULA,
        BlockType.IMAGE,
        BlockType.FORMULA,
        BlockType.TABLE,
    ]
    text, formula, image, paren_formula, table = extraction.blocks
    assert text.candidate is not None
    assert text.candidate.source == CandidateSource.MATHPIX
    assert text.bbox is not None
    assert 0 <= text.bbox.x < 1
    assert formula.text == "$x^2$"
    assert paren_formula.text == "$y=f(x)$"
    assert table.text is not None
    assert table.text.startswith("| A | B |")
    assert "[table" not in table.text
    assert image.metadata["figure_filename"] == "fig_001.png"
    assert image.text == "![](fig_001.png)"
    assert all(
        block.metadata.get("figure_filename") != "extra.jpg"
        for block in extraction.blocks
    )
    processor.process.assert_awaited_once()


@pytest.mark.asyncio
async def test_mathpix_extractor_rejects_empty_result() -> None:
    processor = AsyncMock()
    processor.process = AsyncMock(
        return_value=MathpixDocumentResult(
            pdf_id="pdf-1",
            mmd="",
            lines_json=b"{}",
            mmd_zip=b"",
            pages=(),
            figures=(),
        )
    )
    extractor = MathpixLayoutExtractor(processor)
    with pytest.raises(PermanentJobError, match="no usable blocks"):
        await extractor.extract(
            SourceDocument(b"pdf", SourceDocumentType.PDF, "exam.pdf"),
            PreviewDocument(b"%PDF", 1, (b"p",)),
        )


@pytest.mark.asyncio
async def test_noop_formula_extractor_returns_empty() -> None:
    assignments = await NoOpFormulaExtractor().extract(
        SourceDocument(b"pdf", SourceDocumentType.PDF, "exam.pdf"),
        PreviewDocument(b"%PDF", 1, (b"p",)),
        RawExtraction(blocks=()),
    )
    assert assignments == []


def test_zip_roundtrip_helper_not_required_for_mapping() -> None:
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("fig_001.png", b"img")
    assert buffer.getvalue()


def _extract_result(lines: bytes, mmd: str) -> MathpixDocumentResult:
    return MathpixDocumentResult(
        pdf_id="pdf-1",
        mmd=mmd,
        lines_json=lines,
        mmd_zip=b"PK",
        pages=parse_lines_json(lines),
        figures=(),
    )


def _page_lines(*lines: dict[str, object]) -> bytes:
    return json.dumps(
        {
            "pages": [
                {
                    "page": 1,
                    "page_width": 100,
                    "page_height": 200,
                    "lines": list(lines),
                }
            ]
        }
    ).encode("utf-8")


async def _extract(lines: bytes, mmd: str):
    processor = AsyncMock()
    processor.process = AsyncMock(return_value=_extract_result(lines, mmd))
    return await MathpixLayoutExtractor(processor).extract(
        SourceDocument(b"%PDF", SourceDocumentType.PDF, "exam.pdf"),
        PreviewDocument(pdf_content=b"%PDF", page_count=1, page_images=(b"png",)),
    )


_LATEX_TABULAR = (
    r"\begin{tabular}[t]{|l|l|}"
    r"\hline Thời gian & Số người \\ \hline 8 & 12 \\ \hline \end{tabular}"
)
_MATH_GFM = (
    "| Thời gian (phút) | [0;15) | [15;30) |\n"
    "| :--- | :--- | :--- |\n"
    "| Số người | 8 | 12 |"
)
_SMILES_GFM = (
    "| Hợp chất | Cấu trúc |\n"
    "| :--- | :--- |\n"
    "| Pyrrole | <smiles>c1cc[nH]c1</smiles> |"
)


@pytest.mark.asyncio
async def test_extractor_prefers_mmd_markdown_table_over_latex_tabular() -> None:
    mmd = "Câu 1. Bảng ghép nhóm sau:\n\n" f"{_MATH_GFM}\n\n" "Mốt thuộc nhóm nào?"
    lines = _page_lines(
        {
            "id": "t1",
            "type": "paragraph",
            "text": "Câu 1. Bảng ghép nhóm sau:",
            "text_display": "Câu 1. Bảng ghép nhóm sau:",
        },
        {
            "id": "tbl",
            "type": "table",
            "text": _LATEX_TABULAR,
            "text_display": _LATEX_TABULAR,
        },
    )
    extraction = await _extract(lines, mmd)
    table = next(block for block in extraction.blocks if block.kind is BlockType.TABLE)
    assert table.text == _MATH_GFM
    assert "\\begin{tabular}" not in table.text


@pytest.mark.asyncio
async def test_extractor_table_text_comes_from_mmd_smiles_not_latex() -> None:
    mmd = f"Câu 1.\n\n{_SMILES_GFM}\n"
    lines = _page_lines(
        {
            "id": "t1",
            "type": "paragraph",
            "text": "Câu 1.",
            "text_display": "Câu 1.",
        },
        {
            "id": "tbl",
            "type": "table",
            "text": _LATEX_TABULAR,
            "text_display": _LATEX_TABULAR,
        },
    )
    extraction = await _extract(lines, mmd)
    table = next(block for block in extraction.blocks if block.kind is BlockType.TABLE)
    assert table.text == _SMILES_GFM
    assert "<smiles>c1cc[nH]c1</smiles>" in table.text
    assert "[nH]" in table.text
    assert "\\begin{tabular}" not in table.text


@pytest.mark.asyncio
async def test_extractor_overlays_mmd_table_onto_paragraph_tabular() -> None:
    mmd = f"Câu 1.\n\n{_MATH_GFM}\n"
    lines = _page_lines(
        {
            "id": "t1",
            "type": "paragraph",
            "text": "Câu 1.",
            "text_display": "Câu 1.",
        },
        {
            "id": "tbl",
            "type": "paragraph",
            "text": _LATEX_TABULAR,
            "text_display": _LATEX_TABULAR,
        },
    )
    extraction = await _extract(lines, mmd)
    table = next(block for block in extraction.blocks if block.kind is BlockType.TABLE)
    assert table.text == _MATH_GFM


@pytest.mark.asyncio
async def test_extractor_splices_mmd_table_into_paragraph_with_tabular() -> None:
    mixed = (
        "Câu 1. Một trạm y tế ghi nhận số phút tập thể dục. "
        f"Kết quả được lập thành bảng ghép nhóm sau: {_LATEX_TABULAR} "
        "Mốt của mẫu số liệu ghép nhóm trên thuộc nhóm nào sau đây?"
    )
    mmd = (
        "Câu 1. Một trạm y tế ghi nhận số phút tập thể dục.\n\n"
        f"{_MATH_GFM}\n\n"
        "Mốt của mẫu số liệu ghép nhóm trên thuộc nhóm nào sau đây?"
    )
    lines = _page_lines(
        {
            "id": "t1",
            "type": "paragraph",
            "text": mixed,
            "text_display": mixed,
        },
    )
    extraction = await _extract(lines, mmd)
    block = extraction.blocks[0]
    assert block.kind is BlockType.TEXT
    assert "Câu 1." in (block.text or "")
    assert _MATH_GFM in (block.text or "")
    assert "Mốt của mẫu số liệu" in (block.text or "")
    assert "\\begin{tabular}" not in (block.text or "")


@pytest.mark.asyncio
async def test_extractor_inserts_extra_mmd_tables_without_inventing_cells() -> None:
    second = "| A | B |\n| :--- | :--- |\n| 1 | 2 |"
    mmd = f"Câu 1.\n\n{_MATH_GFM}\n\n{_SMILES_GFM}\n\n{second}\n"
    lines = _page_lines(
        {
            "id": "t1",
            "type": "paragraph",
            "text": "Câu 1.",
            "text_display": "Câu 1.",
        },
        {
            "id": "tbl",
            "type": "table",
            "text": _LATEX_TABULAR,
            "text_display": _LATEX_TABULAR,
        },
    )
    extraction = await _extract(lines, mmd)
    tables = [block for block in extraction.blocks if block.kind is BlockType.TABLE]
    assert [block.text for block in tables] == [_MATH_GFM, _SMILES_GFM, second]
    assert tables[1].source_id == "mathpix-mmd-table-0"
    assert tables[2].source_id == "mathpix-mmd-table-1"
    assert extraction.blocks[1].kind is BlockType.TABLE
    assert extraction.blocks[2].kind is BlockType.TABLE


@pytest.mark.asyncio
async def test_extractor_keeps_gfm_when_mmd_has_no_table() -> None:
    lines = _page_lines(
        {
            "id": "tbl",
            "type": "table",
            "text": _MATH_GFM,
            "text_display": _MATH_GFM,
        },
    )
    extraction = await _extract(lines, "Câu 1. Không có bảng trong mmd.")
    table = extraction.blocks[0]
    assert table.kind is BlockType.TABLE
    assert table.text == _MATH_GFM


@pytest.mark.asyncio
async def test_extractor_does_not_regex_convert_tabular_when_mmd_lacks_table() -> None:
    lines = _page_lines(
        {
            "id": "tbl",
            "type": "table",
            "text": _LATEX_TABULAR,
            "text_display": _LATEX_TABULAR,
        },
    )
    extraction = await _extract(lines, "Câu 1. Không có bảng markdown.")
    table = extraction.blocks[0]
    assert table.kind is BlockType.TABLE
    assert table.text == _LATEX_TABULAR
    assert "\\begin{tabular}" in table.text


@pytest.mark.asyncio
async def test_extractor_does_not_attach_leftover_figure_to_unmatched_image_line() -> (
    None
):
    lines = json.dumps(
        {
            "pages": [
                {
                    "page": 1,
                    "page_width": 100,
                    "page_height": 200,
                    "lines": [
                        {
                            "id": "q2",
                            "type": "paragraph",
                            "text": "Câu 2. Cho hàm số có đồ thị",
                            "text_display": "Câu 2. Cho hàm số có đồ thị",
                        },
                        {
                            "id": "img",
                            "type": "diagram",
                            "text": "",
                            "text_display": "",
                            "region": {
                                "top_left_x": 10,
                                "top_left_y": 80,
                                "width": 40,
                                "height": 40,
                            },
                        },
                        {
                            "id": "q8",
                            "type": "paragraph",
                            "text": "Câu 8. Cho f(x) liên tục",
                            "text_display": "Câu 8. Cho f(x) liên tục",
                        },
                    ],
                }
            ]
        }
    ).encode("utf-8")
    filename = "3cc88786-8e49-4bd6-b52f-ae17c558d271-1.jpg"
    result = MathpixDocumentResult(
        pdf_id="pdf-1",
        mmd="Câu 2",
        lines_json=lines,
        mmd_zip=b"PK",
        pages=parse_lines_json(lines),
        figures=(
            MathpixFigure(filename=filename, content=b"jpg", content_type="image/jpeg"),
        ),
    )
    processor = AsyncMock()
    processor.process = AsyncMock(return_value=result)
    extraction = await MathpixLayoutExtractor(processor).extract(
        SourceDocument(b"%PDF", SourceDocumentType.PDF, "exam.pdf"),
        PreviewDocument(pdf_content=b"%PDF", page_count=1, page_images=(b"png",)),
    )
    kinds = [block.kind for block in extraction.blocks]
    assert kinds == [BlockType.TEXT, BlockType.IMAGE, BlockType.TEXT]
    image = extraction.blocks[1]
    assert image.metadata.get("figure_filename") is None
    assert image.text in {None, "", "[image]"}
    assert all(
        block.metadata.get("figure_filename") != filename for block in extraction.blocks
    )
    assert extraction.blocks[-1].text == "Câu 8. Cho f(x) liên tục"


@pytest.mark.asyncio
async def test_extractor_keeps_list_item_metadata_and_skips_false_wrappers() -> None:
    lines = _page_lines(
        {
            "id": "wrap",
            "type": "list",
            "conversion_output": False,
            "text": "",
            "text_display": "",
        },
        {
            "id": "a1",
            "type": "list_item",
            "parent_id": "wrap",
            "column": 0,
            "text": "(a) PVC là polymer",
            "text_display": "(a) PVC là polymer",
            "conversion_output": True,
        },
        {
            "id": "mc",
            "type": "multiple_choice_block",
            "conversion_output": False,
            "text": "",
            "text_display": "",
        },
        {
            "id": "chA",
            "type": "text",
            "parent_id": "mc",
            "column": 1,
            "text": "A. (a), (b), (c).",
            "text_display": "A. (a), (b), (c).",
            "conversion_output": True,
        },
    )
    extraction = await _extract(lines, "")
    kinds = [block.kind for block in extraction.blocks]
    assert kinds == [BlockType.TEXT, BlockType.TEXT]
    item, choice = extraction.blocks
    assert item.metadata["mathpix_type"] == "list_item"
    assert item.metadata["parent_id"] == "wrap"
    assert item.metadata["parent_mathpix_type"] == "list"
    assert item.metadata["column"] == 0
    assert item.kind is BlockType.TEXT
    assert choice.metadata["parent_id"] == "mc"
    assert choice.metadata["parent_mathpix_type"] == "multiple_choice_block"
    assert choice.metadata["column"] == 1


@pytest.mark.asyncio
async def test_extractor_omits_table_confidence_zero() -> None:
    lines = _page_lines(
        {
            "id": "tbl",
            "type": "table",
            "text": "| A | B |\n| --- | --- |\n| 1 | 2 |",
            "text_display": "| A | B |\n| --- | --- |\n| 1 | 2 |",
            "confidence_rate": 0,
        }
    )
    extraction = await _extract(lines, "| A | B |\n| --- | --- |\n| 1 | 2 |")
    table = extraction.blocks[0]
    assert table.kind is BlockType.TABLE
    assert table.candidate is not None
    assert table.candidate.confidence is None
