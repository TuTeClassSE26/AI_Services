"""Unit tests for Mathpix office-file preview reconstruction."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

from app.clients.mathpix_client import MathpixDocumentResult, parse_lines_json
from app.schemas.exam_imports import SourceDocumentType
from app.services.exam_import.mathpix_preview_generator import (
    MathpixPreviewGenerator,
    build_preview_from_mathpix,
)
from app.services.exam_import_stages import PreviewDocument, SourceDocument


def test_build_preview_from_mathpix_pages() -> None:
    lines_json = json.dumps(
        {
            "pages": [
                {
                    "page": 1,
                    "page_width": 80,
                    "page_height": 100,
                    "lines": [
                        {
                            "id": "l1",
                            "type": "paragraph",
                            "text": "Câu 1",
                            "region": {
                                "top_left_x": 5,
                                "top_left_y": 5,
                                "width": 40,
                                "height": 10,
                            },
                        }
                    ],
                }
            ]
        }
    ).encode("utf-8")
    result = MathpixDocumentResult(
        pdf_id="pdf-1",
        mmd="Câu 1",
        lines_json=lines_json,
        mmd_zip=b"",
        pages=parse_lines_json(lines_json),
        figures=(),
    )

    preview = build_preview_from_mathpix(result)

    assert preview.page_count == 1
    assert preview.pdf_content.startswith(b"%PDF")
    assert len(preview.page_images) == 1
    assert preview.page_images[0][:8] == b"\x89PNG\r\n\x1a\n"


async def test_generate_uses_libreoffice_pdf_for_office_source() -> None:
    processor = MagicMock()
    processor.process = AsyncMock()
    expected = PreviewDocument(
        pdf_content=b"%PDF-libreoffice", page_count=5, page_images=()
    )
    pdf_generator = MagicMock()
    pdf_generator.generate = AsyncMock(return_value=expected)
    source = SourceDocument(b"PK\x03\x04docx", SourceDocumentType.DOCX, "exam.docx")

    preview = await MathpixPreviewGenerator(processor, pdf_generator).generate(source)

    assert preview is expected
    pdf_generator.generate.assert_awaited_once_with(source)
    processor.process.assert_not_called()
