"""Unit tests for page-split essay / Đúng-Sai question merge."""

from __future__ import annotations

from uuid import uuid4

from app.schemas.exam_imports import StructuredQuestion
from app.services.exam_import.question_merge import (
    is_incomplete_dung_sai_stem,
    is_orphan_items,
    merge_split_essay_questions,
    renumber_sequences,
)


def test_detect_incomplete_and_orphan() -> None:
    assert is_incomplete_dung_sai_stem("Câu 3: Xét mệnh đề")
    assert not is_incomplete_dung_sai_stem("Câu 3: Xét\na) đúng\nb) sai")
    assert is_orphan_items("a) mệnh đề 1\nb) mệnh đề 2")
    assert not is_orphan_items("Câu 3: a) mệnh đề")


def test_merge_orphan_items_into_incomplete_stem() -> None:
    prev_id = uuid4()
    next_id = uuid4()
    questions = [
        StructuredQuestion(
            sequence=3,
            stem="Câu 3: Xét các mệnh đề sau",
            source_block_ids=[prev_id],
        ),
        StructuredQuestion(
            sequence=4,
            stem="a) P đúng\nb) Q sai",
            source_block_ids=[next_id],
        ),
    ]
    merged = merge_split_essay_questions(questions)
    assert len(merged) == 1
    assert "Câu 3" in merged[0].stem
    assert "a) P đúng" in merged[0].stem
    assert prev_id in merged[0].source_block_ids
    assert next_id in merged[0].source_block_ids


def test_merge_prefers_complete_rebuild() -> None:
    questions = [
        StructuredQuestion(
            sequence=3,
            stem="Câu 3: Xét các mệnh đề",
            source_block_ids=[uuid4()],
        ),
        StructuredQuestion(
            sequence=3,
            stem="Câu 3: Xét các mệnh đề\na) P\nb) Q",
            source_block_ids=[uuid4()],
        ),
    ]
    merged = merge_split_essay_questions(questions)
    assert len(merged) == 1
    assert "a) P" in merged[0].stem


def test_renumber_sequences() -> None:
    questions = [
        StructuredQuestion(sequence=9, stem="A", source_block_ids=[uuid4()]),
        StructuredQuestion(sequence=1, stem="B", source_block_ids=[uuid4()]),
    ]
    renumbered = renumber_sequences(questions)
    assert [q.sequence for q in renumbered] == [1, 2]
