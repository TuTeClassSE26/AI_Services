"""Structural tests for detoan1trang.pdf (page 1/4, 8 MCQs).

Does not call Azure, OpenAI, or Pix2Tex. Does not treat GPT wording as golden.
The PDF is a single raster page; pymupdf has no selectable text.
"""

from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID, uuid5

import pymupdf
import pytest
from app.schemas.exam_imports import (
    BlockType,
    BoundingBox,
    Candidate,
    CandidateSource,
    DocumentBlock,
    QuestionChoice,
    ReviewIssueType,
    StructuredQuestion,
)
from app.services.exam_import.post_validation_rules import MissingFigureRule
from app.services.exam_import.post_validator import DefaultPostValidator

_FIXTURE_DIR = Path(__file__).resolve().parents[3] / "fixtures" / "exam_import"
_PDF = _FIXTURE_DIR / "detoan1trang.pdf"
_SPEC = _FIXTURE_DIR / "expected" / "detoan1trang_structure.json"
_NS = UUID("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
_LABELS = ("A", "B", "C", "D")


def _load_spec() -> dict:
    return json.loads(_SPEC.read_text(encoding="utf-8"))


def _block_id(name: str) -> UUID:
    return uuid5(_NS, name)


def _bbox(top: float) -> BoundingBox:
    return BoundingBox(x=0.08, y=top, width=0.84, height=0.06)


def _build_exam_from_spec(
    spec: dict,
) -> tuple[list[DocumentBlock], list[StructuredQuestion]]:
    blocks: list[DocumentBlock] = []
    questions: list[StructuredQuestion] = []
    y = 0.08
    for item in spec["questions"]:
        seq = item["sequence"]
        stem_id = _block_id(f"q{seq}-stem")
        source_ids = [stem_id]
        if seq == 2:
            stem = f"Câu {seq}. Cho hàm số y = f(x) có đồ thị như hình vẽ bên dưới."
        elif seq == 1:
            stem = f"Câu {seq}. Kết quả được lập thành bảng ghép nhóm sau."
        else:
            stem = f"Câu {seq}."
        blocks.append(
            DocumentBlock(
                block_id=stem_id,
                page_number=1,
                block_type=BlockType.TEXT,
                bbox=_bbox(y),
                text=stem,
            )
        )
        y = min(y + 0.07, 0.88)
        if item["hasTable"]:
            table_id = _block_id(f"q{seq}-table")
            source_ids.append(table_id)
            blocks.append(
                DocumentBlock(
                    block_id=table_id,
                    page_number=1,
                    block_type=BlockType.TABLE,
                    bbox=_bbox(y),
                    text="[0;15) 8 | [15;30) 12 | [30;45) 18",
                )
            )
            y = min(y + 0.07, 0.88)
        if item["hasImage"]:
            image_id = _block_id(f"q{seq}-image")
            source_ids.append(image_id)
            blocks.append(
                DocumentBlock(
                    block_id=image_id,
                    page_number=1,
                    block_type=BlockType.IMAGE,
                    bbox=_bbox(y),
                    text="",
                )
            )
            y = min(y + 0.07, 0.88)
        if item["hasFormula"]:
            formula_id = _block_id(f"q{seq}-formula")
            source_ids.append(formula_id)
            blocks.append(
                DocumentBlock(
                    block_id=formula_id,
                    page_number=1,
                    block_type=BlockType.FORMULA,
                    bbox=_bbox(y),
                    text=r"x^{2}+y^{2}+z^{2}",
                    candidates=[
                        Candidate(
                            source=CandidateSource.AZURE,
                            value=r"x^{2}+y^{2}+z^{2}",
                            confidence=0.9,
                        )
                    ],
                )
            )
            y = min(y + 0.07, 0.88)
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


def test_structure_spec_describes_eight_questions_on_one_page() -> None:
    spec = _load_spec()
    assert spec["pageCount"] == 1
    assert spec["questionsInFile"] == 8
    assert spec["headerClaimsPageCount"] == 4
    assert spec["headerClaimsQuestionCount"] == 12
    assert spec["isRasterPage"] is True
    sequences = [q["sequence"] for q in spec["questions"]]
    assert sequences == list(range(1, 9))
    assert all(q["choiceCount"] == 4 for q in spec["questions"])
    by_seq = {q["sequence"]: q for q in spec["questions"]}
    assert by_seq[1]["hasTable"] is True
    assert by_seq[2]["hasImage"] is True
    assert by_seq[2]["figureRefInStem"] is True
    for seq in (3, 6, 7, 8):
        assert by_seq[seq]["hasFormula"] is True
    for seq in (4, 5):
        assert by_seq[seq]["hasFormula"] is False
        assert by_seq[seq]["hasImage"] is False


def test_pdf_is_single_raster_page_without_selectable_text() -> None:
    assert _PDF.exists(), f"Missing fixture {_PDF}"
    doc = pymupdf.open(_PDF)
    try:
        assert doc.is_pdf
        assert not doc.is_repaired
        assert doc.page_count == 1
        page = doc[0]
        assert page.get_text().strip() == ""
        images = page.get_images()
        assert len(images) >= 1
    finally:
        doc.close()


@pytest.mark.asyncio
async def test_eight_complete_mcqs_pass_post_validator() -> None:
    spec = _load_spec()
    blocks, questions = _build_exam_from_spec(spec)
    assert len(questions) == 8
    assert {q.sequence for q in questions} == set(range(1, 9))
    assert any(b.block_type == BlockType.TABLE for b in blocks)
    assert any(b.block_type == BlockType.IMAGE for b in blocks)
    formula_count = sum(1 for b in blocks if b.block_type == BlockType.FORMULA)
    assert formula_count == 4

    issues = await DefaultPostValidator().validate(blocks, questions)
    types = {i.issue_type for i in issues}
    assert ReviewIssueType.QUESTION_SEQUENCE_WARNING not in types
    assert ReviewIssueType.MISSING_CHOICE not in types
    assert ReviewIssueType.MISSING_FIGURE not in types


@pytest.mark.asyncio
async def test_sequence_rule_does_not_require_questions_9_to_12() -> None:
    """Header may say 12 questions; this file only contains Câu 1–8."""
    spec = _load_spec()
    blocks, questions = _build_exam_from_spec(spec)
    issues = await DefaultPostValidator().validate(blocks, questions)
    assert not any(
        i.issue_type == ReviewIssueType.QUESTION_SEQUENCE_WARNING
        and i.metadata.get("missing_sequence") in {9, 10, 11, 12}
        for i in issues
    )


@pytest.mark.asyncio
async def test_question_2_without_linked_image_is_missing_figure() -> None:
    spec = _load_spec()
    blocks, questions = _build_exam_from_spec(spec)
    q2 = next(q for q in questions if q.sequence == 2)
    q2.source_block_ids = [q2.source_block_ids[0]]
    issues = MissingFigureRule().validate(blocks, [q2])
    assert any(i.issue_type == ReviewIssueType.MISSING_FIGURE for i in issues)
