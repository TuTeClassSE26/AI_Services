# Exam import fixtures

Synthetic / allowed fixtures for unit and integration tests. Do **not** call Azure,
OpenAI, Pix2Tex, or S3 from `generate_fixtures.py`.

```bash
python tests/fixtures/exam_import/generate_fixtures.py
```

## AI-05 golden checklist

| Plan requirement | Fixture | Expected / tests |
|---|---|---|
| 1 PDF | `detoan1trang.pdf`, `sample_text.pdf` / `sample_real.pdf` | `expected/detoan1trang_structure.json`; structure + preview tests |
| 1 DOCX | `sample_omml.docx`, `11_ktra-gt-chuong-i-ham-so-de-1_chinh sua.docx` | OMML extract; `expected/ham_so_de1_structure.json` |
| 1 formula-heavy | `sample_formula_image.docx` + `formula_page.png` | Image extract + mocked Pix2Tex crop tests |
| 1 conflict | `expected/document_blocks.json` | `expected/review_issues.json` (risk golden) |

Do not commit GPT wording from live quality runs as golden text (unstable).

## File index

| File | Purpose |
|---|---|
| `sample_text.pdf` / `sample_real.pdf` | 2-page digital PDF (portrait then landscape) for preview and H04/AI-06 |
| `sample_scan.pdf` | One-page rasterized “scan” PDF |
| `detoan1trang.pdf` | One-page raster math MCQ (Câu 1–8). Structure only |
| `expected/detoan1trang_structure.json` | 8-question layout spec |
| `11_ktra-gt-chuong-i-ham-so-de-1_chinh sua.docx` | Giải tích ch.I (Câu 1–18). OLE/WMF formulas; Q8/Q10 drawings |
| `expected/ham_so_de1_structure.json` | 18-question layout spec; header claims 30 |
| `sample_real.docx` | Paragraph, table, page break for LibreOffice preview |
| `sample_omml.docx` | Word math (`a/b`) → OMML LaTeX candidate |
| `sample_formula_image.docx` | Embedded PNG drawing (`formula_page.png`) |
| `formula_page.png` | Shared formula-like image |
| `azure_layout.json` | Mock Azure layout for extractor unit tests |
| `expected/raw_extraction.json` | Golden raw extraction summary |
| `expected/document_blocks.json` | Shared blocks for risk/GPT (includes formula conflict) |
| `expected/structured_questions.json` | Golden structured questions |
| `expected/review_issues.json` | Risk evaluator output for `document_blocks.json` |
| `expected/kiet_document_blocks_pdf.json` | Golden normalized PDF blocks / bbox |

`raw_extraction.json` is **not** regenerated against live Azure.
