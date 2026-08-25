# Exam import fixtures

Synthetic files for unit and integration tests. No PII and no real exam content.

Generate or refresh binaries and `expected/review_issues.json`:

```bash
python tests/fixtures/exam_import/generate_fixtures.py
```

Do **not** call Azure, OpenAI, Pix2Tex, or S3 from this script.

| File | Purpose |
|---|---|
| `sample_text.pdf` / `sample_real.pdf` | 2-page digital PDF (portrait then landscape) for preview and H04 tests |
| `detoan1trang.pdf` | One-page raster of a math MCQ exam (Câu 1–8). Structure tests only; not a wording golden |
| `expected/detoan1trang_structure.json` | 8-question layout spec (table / image / formulas); no school or student text |
| `11_ktra-gt-chuong-i-ham-so-de-1_chinh sua.docx` | Giải tích ch.I DOCX (Câu 1–18, ~5 pages). Formulas mostly OLE/WMF; Q8/Q10 drawings |
| `expected/ham_so_de1_structure.json` | 18-question layout spec; header claims 30; not a wording golden |
| `sample_real.docx` | Paragraph, table, page break for LibreOffice preview |
| `sample_omml.docx` | Word math (`a/b`) → OMML LaTeX candidate |
| `sample_formula_image.docx` | Embedded PNG drawing (`formula_page.png`) |
| `formula_page.png` | Shared formula-like image for DOCX embed and Pix2Tex crop tests |
| `azure_layout.json` | Mock Azure layout payload for extractor unit tests |
| `expected/raw_extraction.json` | Golden raw extraction summary |
| `expected/document_blocks.json` | Shared `DocumentBlock[]` for risk and GPT tests (includes formula conflict) |
| `expected/structured_questions.json` | Golden structured questions |
| `expected/review_issues.json` | `RuleBasedRiskEvaluator` output for `document_blocks.json` (`issue_id` omitted) |
| `expected/kiet_document_blocks_pdf.json` | Golden normalized PDF blocks |

`raw_extraction.json` is **not** regenerated against live Azure. Scan/OCR quality is out of scope for these fixtures.
