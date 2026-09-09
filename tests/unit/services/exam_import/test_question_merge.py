"""Unit tests for page-split essay / MCQ question merge."""

from __future__ import annotations

from uuid import uuid4

from app.schemas.exam_imports import QuestionChoice, StructuredQuestion
from app.services.exam_import.question_merge import (
    is_incomplete_dung_sai_stem,
    is_incomplete_mcq,
    is_orphan_items,
    is_orphan_mcq_choices,
    merge_split_essay_questions,
    merge_split_mcq_questions,
    merge_split_questions,
    renumber_sequences,
    unfinished_from_last_question,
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


def test_detect_incomplete_mcq_and_orphan_choices() -> None:
    incomplete = StructuredQuestion(
        sequence=9,
        stem="Câu 9: Giá trị cực tiểu của hàm số là",
        choices=[QuestionChoice(label="A", content="1")],
        source_block_ids=[uuid4()],
    )
    orphan = StructuredQuestion(
        sequence=10,
        stem="B. 2",
        choices=[
            QuestionChoice(label="B", content="2"),
            QuestionChoice(label="C", content="3"),
            QuestionChoice(label="D", content="4"),
        ],
        source_block_ids=[uuid4()],
    )
    assert is_incomplete_mcq(incomplete)
    assert is_orphan_mcq_choices(orphan)
    assert unfinished_from_last_question([incomplete]) is not None
    assert unfinished_from_last_question([incomplete]).kind == "mcq"


def test_merge_orphan_mcq_choices_into_incomplete_question() -> None:
    prev_id = uuid4()
    next_id = uuid4()
    questions = [
        StructuredQuestion(
            sequence=9,
            stem="Câu 9: Giá trị cực tiểu của hàm số là",
            choices=[QuestionChoice(label="A", content="1", source_block_ids=[prev_id])],
            source_block_ids=[prev_id],
        ),
        StructuredQuestion(
            sequence=10,
            stem="B. 2",
            choices=[
                QuestionChoice(label="B", content="2", source_block_ids=[next_id]),
                QuestionChoice(label="C", content="3", source_block_ids=[next_id]),
                QuestionChoice(label="D", content="4", source_block_ids=[next_id]),
            ],
            source_block_ids=[next_id],
        ),
    ]
    merged = merge_split_mcq_questions(questions)
    assert len(merged) == 1
    assert [c.label for c in merged[0].choices] == ["A", "B", "C", "D"]
    assert prev_id in merged[0].source_block_ids
    assert next_id in merged[0].source_block_ids


def test_merge_split_questions_runs_essay_then_mcq() -> None:
    essay_prev = uuid4()
    essay_next = uuid4()
    mcq_prev = uuid4()
    mcq_next = uuid4()
    questions = [
        StructuredQuestion(
            sequence=3,
            stem="Câu 3: Xét các mệnh đề sau",
            source_block_ids=[essay_prev],
        ),
        StructuredQuestion(
            sequence=4,
            stem="a) P đúng\nb) Q sai",
            source_block_ids=[essay_next],
        ),
        StructuredQuestion(
            sequence=9,
            stem="Câu 9: Tìm GTNN",
            choices=[QuestionChoice(label="A", content="1", source_block_ids=[mcq_prev])],
            source_block_ids=[mcq_prev],
        ),
        StructuredQuestion(
            sequence=10,
            stem="B. 2",
            choices=[
                QuestionChoice(label="B", content="2", source_block_ids=[mcq_next]),
                QuestionChoice(label="C", content="3", source_block_ids=[mcq_next]),
                QuestionChoice(label="D", content="4", source_block_ids=[mcq_next]),
            ],
            source_block_ids=[mcq_next],
        ),
    ]
    merged = merge_split_questions(questions)
    assert len(merged) == 2
    assert "a) P đúng" in merged[0].stem
    assert [c.label for c in merged[1].choices] == ["A", "B", "C", "D"]
