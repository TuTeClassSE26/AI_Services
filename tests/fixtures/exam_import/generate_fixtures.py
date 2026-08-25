"""Generate deterministic synthetic exam-import fixtures.

Run from the AI_Services directory:

    python tests/fixtures/exam_import/generate_fixtures.py

No PII. No real exam content. Does not call Azure, OpenAI, Pix2Tex, or S3.
"""

from __future__ import annotations

import asyncio
import io
import json
import zipfile
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw

FIXTURE_DIR = Path(__file__).resolve().parent
EXPECTED_DIR = FIXTURE_DIR / "expected"

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"


def generate_sample_pdf() -> bytes:
    """Create a 2-page PDF with distinct content per page."""
    doc = pymupdf.open()

    page1 = doc.new_page(width=400, height=600)
    page1.insert_text((40, 60), "Integration Test — Page 1", fontsize=16)
    page1.insert_text((40, 100), "This page contains sample paragraph text.")
    page1.insert_text((40, 130), "Line A  |  Line B  |  Line C")
    page1.insert_text((40, 160), "Used for AI-H04 real-file integration.")

    page2 = doc.new_page(width=600, height=400)
    page2.insert_text((40, 60), "Integration Test — Page 2", fontsize=16)
    page2.insert_text((40, 100), "Different dimensions prove page ordering.")
    page2.insert_text((40, 130), "f(x) = x^2 + 2x + 1")

    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def generate_scan_pdf() -> bytes:
    """Create a one-page PDF whose text is a rasterized image (fake scan)."""
    raster = Image.new("RGB", (400, 550), color=(255, 255, 255))
    draw = ImageDraw.Draw(raster)
    draw.text((24, 40), "Scan fixture — Cau 1", fill=(20, 20, 20))
    draw.text((24, 70), "Gia tri cua f(x) = x^2 + 1", fill=(20, 20, 20))
    draw.rectangle((24, 110, 200, 180), outline=(30, 30, 30), width=2)
    draw.text((40, 135), "a / b", fill=(20, 20, 20))
    jpeg = io.BytesIO()
    raster.save(jpeg, format="JPEG", quality=40)
    image_bytes = jpeg.getvalue()

    doc = pymupdf.open()
    page = doc.new_page(width=400, height=550)
    page.insert_image(page.rect, stream=image_bytes)
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def generate_formula_page_png() -> bytes:
    """Small PNG used as an embedded formula image in the DOCX fixture."""
    image = Image.new("RGB", (240, 80), color=(255, 255, 255))
    draw = ImageDraw.Draw(image)
    draw.rectangle((8, 8, 232, 72), outline=(0, 0, 0), width=2)
    draw.text((24, 28), "a / b", fill=(0, 0, 0))
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def generate_sample_docx() -> bytes:
    """Create a minimal DOCX with paragraph, table, page break."""

    content_types = f"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="{_CT}">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml"
    ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml"
    ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>"""

    rels = f"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="{_PKG_REL}">
  <Relationship Id="rId1"
    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
    Target="word/document.xml"/>
</Relationships>"""

    word_rels = f"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="{_PKG_REL}">
  <Relationship Id="rId1"
    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles"
    Target="styles.xml"/>
</Relationships>"""

    styles = f"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="{_W}">
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
  </w:style>
</w:styles>"""

    document_xml = f"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="{_W}">
  <w:body>
    <w:p>
      <w:r><w:t>Integration Test Document</w:t></w:r>
    </w:p>
    <w:p>
      <w:r><w:t>This paragraph is used for AI-H04 real-file integration testing.</w:t></w:r>
    </w:p>
    <w:tbl>
      <w:tblPr>
        <w:tblW w:w="5000" w:type="pct"/>
        <w:tblBorders>
          <w:top w:val="single" w:sz="4" w:space="0" w:color="000000"/>
          <w:left w:val="single" w:sz="4" w:space="0" w:color="000000"/>
          <w:bottom w:val="single" w:sz="4" w:space="0" w:color="000000"/>
          <w:right w:val="single" w:sz="4" w:space="0" w:color="000000"/>
          <w:insideH w:val="single" w:sz="4" w:space="0" w:color="000000"/>
          <w:insideV w:val="single" w:sz="4" w:space="0" w:color="000000"/>
        </w:tblBorders>
      </w:tblPr>
      <w:tr>
        <w:tc><w:p><w:r><w:t>Header A</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>Header B</w:t></w:r></w:p></w:tc>
      </w:tr>
      <w:tr>
        <w:tc><w:p><w:r><w:t>Cell 1</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>Cell 2</w:t></w:r></w:p></w:tc>
      </w:tr>
    </w:tbl>
    <w:p>
      <w:r>
        <w:br w:type="page"/>
      </w:r>
    </w:p>
    <w:p>
      <w:r><w:t>Page 2 - After page break.</w:t></w:r>
    </w:p>
    <w:p>
      <w:r><w:t>f(x) = x^2 + 2x + 1</w:t></w:r>
    </w:p>
  </w:body>
</w:document>""".encode()

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/_rels/document.xml.rels", word_rels)
        zf.writestr("word/document.xml", document_xml)
        zf.writestr("word/styles.xml", styles)
    return buffer.getvalue()


def generate_omml_docx() -> bytes:
    """DOCX with one OMML fraction so unit tests can assert source=omml."""
    document_xml = f"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="{_W}" xmlns:m="{_M}">
  <w:body>
    <w:p>
      <w:r><w:t>Cau 1. Tinh</w:t></w:r>
      <m:oMath>
        <m:f>
          <m:num><m:r><m:t>a</m:t></m:r></m:num>
          <m:den><m:r><m:t>b</m:t></m:r></m:den>
        </m:f>
      </m:oMath>
    </w:p>
  </w:body>
</w:document>""".encode()
    return _minimal_docx(document_xml)


def generate_formula_image_docx(png_bytes: bytes) -> bytes:
    """DOCX that embeds a PNG drawing with alt text for image-formula tests."""
    content_types = f"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="{_CT}">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Default Extension="png" ContentType="image/png"/>
  <Override PartName="/word/document.xml"
    ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""

    pkg_rels = f"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="{_PKG_REL}">
  <Relationship Id="rId1"
    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
    Target="word/document.xml"/>
</Relationships>"""

    word_rels = f"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="{_PKG_REL}">
  <Relationship Id="rIdImage1"
    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
    Target="media/formula.png"/>
</Relationships>"""

    document_xml = f"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="{_W}" xmlns:r="{_R}" xmlns:wp="{_WP}" xmlns:a="{_A}" xmlns:pic="{_PIC}">
  <w:body>
    <w:p>
      <w:r><w:t>Cau 1. Cong thuc anh</w:t></w:r>
    </w:p>
    <w:p>
      <w:r>
        <w:drawing>
          <wp:inline>
            <wp:extent cx="914400" cy="304800"/>
            <wp:docPr id="1" name="Picture" descr="formula image"/>
            <a:graphic>
              <a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">
                <pic:pic>
                  <pic:blipFill>
                    <a:blip r:embed="rIdImage1"/>
                  </pic:blipFill>
                </pic:pic>
              </a:graphicData>
            </a:graphic>
          </wp:inline>
        </w:drawing>
      </w:r>
    </w:p>
  </w:body>
</w:document>""".encode()

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", pkg_rels)
        zf.writestr("word/_rels/document.xml.rels", word_rels)
        zf.writestr("word/document.xml", document_xml)
        zf.writestr("word/media/formula.png", png_bytes)
    return buffer.getvalue()


def _minimal_docx(document_xml: bytes) -> bytes:
    content_types = f"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="{_CT}">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml"
    ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""
    pkg_rels = f"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="{_PKG_REL}">
  <Relationship Id="rId1"
    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
    Target="word/document.xml"/>
</Relationships>"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", pkg_rels)
        zf.writestr("word/document.xml", document_xml)
    return buffer.getvalue()


def generate_review_issues_json() -> list[dict]:
    """Dump RuleBasedRiskEvaluator output for the shared document_blocks fixture."""
    from app.schemas.exam_imports import DocumentBlock
    from app.services.exam_import.rule_based_risk_evaluator import (
        RuleBasedRiskEvaluator,
    )

    blocks_path = EXPECTED_DIR / "document_blocks.json"
    payload = json.loads(blocks_path.read_text(encoding="utf-8"))
    blocks = [DocumentBlock.model_validate(item) for item in payload]

    async def _evaluate() -> list[dict]:
        issues = await RuleBasedRiskEvaluator().evaluate(blocks)
        return [
            issue.model_dump(mode="json", by_alias=True, exclude={"issue_id"})
            for issue in issues
        ]

    return asyncio.run(_evaluate())


def _write(path: Path, content: bytes) -> None:
    path.write_bytes(content)
    print(f"Created {path.name}  ({len(content):,} bytes)")


def main() -> None:
    pdf_bytes = generate_sample_pdf()
    _write(FIXTURE_DIR / "sample_real.pdf", pdf_bytes)
    _write(FIXTURE_DIR / "sample_text.pdf", pdf_bytes)
    _write(FIXTURE_DIR / "sample_scan.pdf", generate_scan_pdf())

    png_bytes = generate_formula_page_png()
    _write(FIXTURE_DIR / "formula_page.png", png_bytes)

    docx_bytes = generate_sample_docx()
    _write(FIXTURE_DIR / "sample_real.docx", docx_bytes)
    _write(FIXTURE_DIR / "sample_omml.docx", generate_omml_docx())
    _write(
        FIXTURE_DIR / "sample_formula_image.docx",
        generate_formula_image_docx(png_bytes),
    )

    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    assert doc.is_pdf and not doc.is_repaired and doc.page_count == 2
    doc.close()

    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as zf:
        assert zf.testzip() is None

    EXPECTED_DIR.mkdir(exist_ok=True)
    issues = generate_review_issues_json()
    issues_path = EXPECTED_DIR / "review_issues.json"
    issues_path.write_text(
        json.dumps(issues, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Created review_issues.json  ({len(issues)} issues)")


if __name__ == "__main__":
    main()
