"""Unit tests for cut-then-classify exam question kinds."""

from app.services.exam_import.question_classifier import (
    InternalQuestionKind,
    classify_cut_question,
    public_question_type,
)


def test_classify_regular_and_statement_mcq() -> None:
    assert (
        classify_cut_question(section_kind=None, choice_count=4, substatement_count=0)
        is InternalQuestionKind.MCQ
    )
    assert (
        classify_cut_question(section_kind=None, choice_count=4, substatement_count=4)
        is InternalQuestionKind.MCQ
    )
    assert (
        classify_cut_question(section_kind=None, choice_count=2, substatement_count=0)
        is InternalQuestionKind.MCQ
    )
    assert (
        classify_cut_question(section_kind=None, choice_count=5, substatement_count=0)
        is InternalQuestionKind.MCQ
    )


def test_classify_true_false_and_essay() -> None:
    assert (
        classify_cut_question(
            section_kind="true_false", choice_count=0, substatement_count=4
        )
        is InternalQuestionKind.TRUE_FALSE
    )
    assert (
        classify_cut_question(
            section_kind=None,
            choice_count=0,
            substatement_count=4,
            stem="Sóng điện từ được ứng dụng nhiều trong thông tin liên lạc.",
            sub_texts=[
                "Sóng điện từ là sóng ngang.",
                "Không thể tạo ra hiện tượng giao thoa.",
            ],
        )
        is InternalQuestionKind.TRUE_FALSE
    )
    assert (
        classify_cut_question(
            section_kind="essay", choice_count=0, substatement_count=4
        )
        is InternalQuestionKind.ESSAY
    )
    assert (
        classify_cut_question(
            section_kind=None,
            choice_count=0,
            substatement_count=4,
            stem="Cho hàm số y = f(x).",
            sub_texts=["Khảo sát sự biến thiên.", "Vẽ đồ thị."],
        )
        is InternalQuestionKind.ESSAY
    )
    assert (
        classify_cut_question(
            section_kind=None,
            choice_count=4,
            substatement_count=4,
            choice_texts=[
                "(a), (b), (c).",
                "(a), (b), (d).",
                "(a), (c), (d).",
                "(b), (c), (d).",
            ],
        )
        is InternalQuestionKind.MCQ
    )
    assert (
        classify_cut_question(
            section_kind=None,
            choice_count=0,
            substatement_count=0,
            stem="Chứng minh rằng hàm số đạt cực trị.",
        )
        is InternalQuestionKind.ESSAY
    )
    assert (
        classify_cut_question(section_kind=None, choice_count=0, substatement_count=0)
        is InternalQuestionKind.UNKNOWN
    )


def test_true_false_section_keeps_cho_stem_and_essay_tasks_stay_essay() -> None:
    assert (
        classify_cut_question(
            section_kind="true_false",
            choice_count=0,
            substatement_count=0,
            stem="Cho các phát biểu sau về ăn mòn kim loại.",
        )
        is InternalQuestionKind.TRUE_FALSE
    )
    assert (
        classify_cut_question(
            section_kind="true_false",
            choice_count=0,
            substatement_count=4,
            stem="Cho hàm số y = f(x).",
            sub_texts=["Tính đạo hàm.", "Vẽ đồ thị."],
        )
        is InternalQuestionKind.ESSAY
    )


def test_classify_unknown_and_public_mapping() -> None:
    assert (
        classify_cut_question(section_kind=None, choice_count=0, substatement_count=4)
        is InternalQuestionKind.TRUE_FALSE
    )
    assert public_question_type(InternalQuestionKind.TRUE_FALSE) == "true_false"
    assert public_question_type(InternalQuestionKind.MCQ) == "mcq"
    assert public_question_type(InternalQuestionKind.ESSAY) == "essay"
    assert public_question_type(InternalQuestionKind.UNKNOWN) is None
