"""Structural tests for the Giải tích chương I DOCX (18 MCQs, 5 pages).

Does not call Azure, OpenAI, or Pix2Tex. Does not treat GPT wording as golden.
Formulas in the DOCX are mostly OLE/WMF, not OMML; DocxExtractor yields text +
two drawing images (Câu 8 graph, Câu 10 bảng biến thiên).
"""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from uuid import UUID, uuid5
from xml.etree import ElementTree as ET

import pytest
from app.schemas.exam_imports import (
    BlockType,
    BoundingBox,
    Candidate,
    CandidateSource,
    DocumentBlock,
    QuestionChoice,
    ReviewIssueType,
    SourceDocumentType,
    StructuredQuestion,
)
from app.services.exam_import.docx_extractor import DocxExtractor
from app.services.exam_import.post_validation_rules import MissingFigureRule
from app.services.exam_import.post_validator import DefaultPostValidator
from app.services.exam_import_stages import PreviewDocument, SourceDocument

_FIXTURE_DIR = Path(__file__).resolve().parents[3] / "fixtures" / "exam_import"
_DOCX = _FIXTURE_DIR / "11_ktra-gt-chuong-i-ham-so-de-1_chinh sua.docx"
_SPEC = _FIXTURE_DIR / "expected" / "ham_so_de1_structure.json"
_NS = UUID("bbbbbbbb-cccc-dddd-eeee-ffffffffffff")
_LABELS = ("A", "B", "C", "D")
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _load_spec() -> dict:
    return json.loads(_SPEC.read_text(encoding="utf-8"))


def _block_id(name: str) -> UUID:
    return uuid5(_NS, name)


def _bbox(top: float) -> BoundingBox:
    return BoundingBox(x=0.08, y=top, width=0.84, height=0.05)


def _stem_for(seq: int, figure_ref: bool) -> str:
    if seq == 8:
        return (
            f"Câu {seq}: Cho hàm số y = ax^3 + bx^2 + cx + d " "có đồ thị như hình vẽ."
        )
    if seq == 10:
        return f"Câu {seq}: Cho hàm số y = f(x) có bảng biến thiên sau."
    if figure_ref:
        return f"Câu {seq}: Cho hàm số có đồ thị như hình vẽ bên."
    return f"Câu {seq}."


def _build_exam_from_spec(
    spec: dict,
) -> tuple[list[DocumentBlock], list[StructuredQuestion]]:
    blocks: list[DocumentBlock] = []
    questions: list[StructuredQuestion] = []
    y = 0.05
    for item in spec["questions"]:
        seq = item["sequence"]
        stem_id = _block_id(f"q{seq}-stem")
        source_ids = [stem_id]
        stem = _stem_for(seq, item["figureRefInStem"])
        page = 1 + (seq - 1) // 4
        blocks.append(
            DocumentBlock(
                block_id=stem_id,
                page_number=page,
                block_type=BlockType.TEXT,
                bbox=_bbox(y),
                text=stem,
            )
        )
        y = 0.05 + ((seq % 4) * 0.2)
        if item["hasTable"]:
            table_id = _block_id(f"q{seq}-table")
            source_ids.append(table_id)
            blocks.append(
                DocumentBlock(
                    block_id=table_id,
                    page_number=page,
                    block_type=BlockType.TABLE,
                    bbox=_bbox(min(y + 0.05, 0.9)),
                    text="bang bien thien",
                )
            )
        if item["hasImage"]:
            image_id = _block_id(f"q{seq}-image")
            source_ids.append(image_id)
            blocks.append(
                DocumentBlock(
                    block_id=image_id,
                    page_number=page,
                    block_type=BlockType.IMAGE,
                    bbox=_bbox(min(y + 0.05, 0.9)),
                    text="",
                )
            )
        if item["hasFormula"]:
            formula_id = _block_id(f"q{seq}-formula")
            source_ids.append(formula_id)
            blocks.append(
                DocumentBlock(
                    block_id=formula_id,
                    page_number=page,
                    block_type=BlockType.FORMULA,
                    bbox=_bbox(min(y + 0.08, 0.9)),
                    text=r"y=x^{3}",
                    candidates=[
                        Candidate(
                            source=CandidateSource.PIX2TEX,
                            value=r"y=x^{3}",
                            confidence=0.85,
                        )
                    ],
                )
            )
        choices = [
            QuestionChoice(
                label=label,
                content=f"option {label}",
                source_block_ids=[stem_id],
            )
            for label in _LABELS[: item["choiceCount"]]
        ]
        questions.append(
            StructuredQuestion(
                sequence=seq,
                stem=stem,
                choices=choices,
                source_block_ids=source_ids,
            )
        )
    return blocks, questions


def test_structure_spec_describes_eighteen_questions() -> None:
    spec = _load_spec()
    assert spec["pageCount"] == 5
    assert spec["questionsInFile"] == 18
    assert spec["headerClaimsQuestionCount"] == 30
    assert spec["ommlCount"] == 0
    assert spec["formulasAreOleOrWmf"] is True
    sequences = [q["sequence"] for q in spec["questions"]]
    assert sequences == list(range(1, 19))
    assert all(q["choiceCount"] == 4 for q in spec["questions"])
    by_seq = {q["sequence"]: q for q in spec["questions"]}
    assert by_seq[8]["hasImage"] is True
    assert by_seq[8]["figureRefInStem"] is True
    assert by_seq[10]["hasImage"] is True
    assert by_seq[10]["figureRefInStem"] is True
    assert by_seq[10]["hasFormula"] is False
    formula_seqs = [q["sequence"] for q in spec["questions"] if q["hasFormula"]]
    assert formula_seqs == [
        1,
        2,
        3,
        4,
        5,
        6,
        7,
        8,
        9,
        11,
        12,
        13,
        14,
        15,
        16,
        17,
        18,
    ]


def test_docx_zip_has_ole_wmf_formulas_and_two_drawings() -> None:
    assert _DOCX.exists(), f"Missing fixture {_DOCX}"
    with zipfile.ZipFile(_DOCX) as archive:
        names = archive.namelist()
        media = [n for n in names if n.startswith("word/media/")]
        assert len(media) >= 2
        wmf = [n for n in media if n.lower().endswith(".wmf")]
        assert len(wmf) >= 10
        xml = archive.read("word/document.xml").decode("utf-8", errors="replace")
        assert "<m:oMath" not in xml
        assert xml.count("<w:drawing") == 2
        assert xml.count("<w:object") >= 10
        root = ET.fromstring(archive.read("word/document.xml"))
        plain = "".join((node.text or "") for node in root.iter(f"{_W}t") if node.text)
        assert "30 câu hỏi" in plain
        numbers = re.findall(r"Câu\s*(\d+)", plain)
        assert numbers == [str(i) for i in range(1, 19)]


@pytest.mark.asyncio
async def test_docx_extractor_finds_eighteen_stems_and_two_images() -> None:
    """OOXML layer: stems + graph/BBT drawings; OLE/WMF formulas are not OMML.

    Formula content for this fixture is expected only after LibreOffice preview
    → Azure layout → Pix2Tex (AI-04 known limitation).
    """
    source = SourceDocument(
        _DOCX.read_bytes(),
        SourceDocumentType.DOCX,
        _DOCX.name,
    )
    preview = PreviewDocument(pdf_content=b"%PDF-1.4 preview", page_count=5)
    result = await DocxExtractor().extract(source, preview)

    text_with_cau = [
        block
        for block in result.blocks
        if block.kind == BlockType.TEXT and block.text and "Câu" in block.text
    ]
    assert len(text_with_cau) == 18
    images = [block for block in result.blocks if block.kind == BlockType.IMAGE]
    assert len(images) == 2
    formulas = [block for block in result.blocks if block.kind == BlockType.FORMULA]
    assert formulas == []


@pytest.mark.asyncio
async def test_eighteen_complete_mcqs_pass_post_validator() -> None:
    spec = _load_spec()
    blocks, questions = _build_exam_from_spec(spec)
    assert len(questions) == 18
    assert {q.sequence for q in questions} == set(range(1, 19))
    assert sum(1 for b in blocks if b.block_type == BlockType.IMAGE) == 2
    assert sum(1 for b in blocks if b.block_type == BlockType.FORMULA) == 17

    issues = await DefaultPostValidator().validate(blocks, questions)
    types = {i.issue_type for i in issues}
    assert ReviewIssueType.QUESTION_SEQUENCE_WARNING not in types
    assert ReviewIssueType.MISSING_CHOICE not in types
    assert ReviewIssueType.MISSING_FIGURE not in types


@pytest.mark.asyncio
async def test_sequence_rule_does_not_require_questions_19_to_30() -> None:
    """Header may say 30 questions; this file only contains Câu 1–18."""
    spec = _load_spec()
    blocks, questions = _build_exam_from_spec(spec)
    issues = await DefaultPostValidator().validate(blocks, questions)
    assert not any(
        i.issue_type == ReviewIssueType.QUESTION_SEQUENCE_WARNING
        and i.metadata.get("missing_sequence") is not None
        and int(i.metadata["missing_sequence"]) > 18
        for i in issues
    )


@pytest.mark.asyncio
async def test_question_8_without_linked_image_is_missing_figure() -> None:
    spec = _load_spec()
    blocks, questions = _build_exam_from_spec(spec)
    q8 = next(q for q in questions if q.sequence == 8)
    q8.source_block_ids = [q8.source_block_ids[0]]
    issues = MissingFigureRule().validate(blocks, [q8])
    assert any(i.issue_type == ReviewIssueType.MISSING_FIGURE for i in issues)


@pytest.mark.asyncio
async def test_question_10_without_linked_image_is_missing_figure() -> None:
    spec = _load_spec()
    blocks, questions = _build_exam_from_spec(spec)
    q10 = next(q for q in questions if q.sequence == 10)
    q10.source_block_ids = [q10.source_block_ids[0]]
    issues = MissingFigureRule().validate(blocks, [q10])
    assert any(i.issue_type == ReviewIssueType.MISSING_FIGURE for i in issues)
