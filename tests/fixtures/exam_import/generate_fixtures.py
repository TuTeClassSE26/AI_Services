"""Generate deterministic real-file fixtures for AI-H04 integration tests.

Run once to create:
  tests/fixtures/exam_import/sample_real.pdf   — 2-page PDF
  tests/fixtures/exam_import/sample_real.docx  — paragraph + table + page break

No PII.  No real exam content.  Fully reproducible.
"""

import io
import zipfile
from pathlib import Path

import pymupdf

FIXTURE_DIR = Path(__file__).resolve().parent


def generate_sample_pdf() -> bytes:
    """Create a 2-page PDF with distinct content per page."""
    doc = pymupdf.open()

    # Page 1 — portrait A5-ish (400×600)
    page1 = doc.new_page(width=400, height=600)
    page1.insert_text((40, 60), "Integration Test — Page 1", fontsize=16)
    page1.insert_text((40, 100), "This page contains sample paragraph text.")
    page1.insert_text((40, 130), "Line A  |  Line B  |  Line C")
    page1.insert_text((40, 160), "Used for AI-H04 real-file integration.")

    # Page 2 — landscape-ish (600×400) to verify page order via geometry
    page2 = doc.new_page(width=600, height=400)
    page2.insert_text((40, 60), "Integration Test — Page 2", fontsize=16)
    page2.insert_text((40, 100), "Different dimensions prove page ordering.")
    page2.insert_text((40, 130), "f(x) = x^2 + 2x + 1")

    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def generate_sample_docx() -> bytes:
    """Create a minimal DOCX with paragraph, table, page break."""

    content_types = b"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml"
    ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml"
    ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>"""

    rels = b"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1"
    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
    Target="word/document.xml"/>
</Relationships>"""

    word_rels = b"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1"
    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles"
    Target="styles.xml"/>
</Relationships>"""

    styles = b"""\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
  </w:style>
</w:styles>"""

    # Document with: paragraph, table (2x2), page break, second paragraph
    document_xml = """\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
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
</w:document>""".encode("utf-8")

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/_rels/document.xml.rels", word_rels)
        zf.writestr("word/document.xml", document_xml)
        zf.writestr("word/styles.xml", styles)
    return buffer.getvalue()


def main() -> None:
    pdf_path = FIXTURE_DIR / "sample_real.pdf"
    docx_path = FIXTURE_DIR / "sample_real.docx"

    pdf_bytes = generate_sample_pdf()
    pdf_path.write_bytes(pdf_bytes)
    print(f"Created {pdf_path}  ({len(pdf_bytes):,} bytes)")

    docx_bytes = generate_sample_docx()
    docx_path.write_bytes(docx_bytes)
    print(f"Created {docx_path}  ({len(docx_bytes):,} bytes)")

    # Validate PDF
    doc = pymupdf.open(str(pdf_path))
    assert doc.is_pdf, "Generated file is not a PDF"
    assert not doc.is_repaired, "Generated PDF was repaired"
    assert doc.page_count == 2, f"Expected 2 pages, got {doc.page_count}"
    doc.close()
    print("PDF validation passed: is_pdf=True, is_repaired=False, pages=2")

    # Validate DOCX
    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as zf:
        names = set(zf.namelist())
        assert "[Content_Types].xml" in names
        assert "word/document.xml" in names
        assert zf.testzip() is None, "DOCX CRC failed"
    print("DOCX validation passed: valid OOXML ZIP")


if __name__ == "__main__":
    main()
