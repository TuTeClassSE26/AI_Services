"""Regression tests for the AI test report of 04/12/2026 (TuteClass on tuteclass.site)."""

import json
from types import SimpleNamespace

from app.schemas.essay_grading import StepEvaluation, StepEvaluationStatus
from app.schemas.exam_imports import (
    BlockType,
    DocumentBlock,
    StructuredQuestion,
    score_written_in_stem,
)
from app.services.assignment_generation.quality_gate import (
    STEM_HAS_NO_TASK,
    check_question_quality,
)
from app.services.essay_grading.rubric_generator import (
    CONSISTENCY_PREFIX,
    validate_rubric_consistency,
)
from app.services.essay_grading.step_alignment_service import (
    _only_final_step_marked_wrong,
)
from app.services.exam_import.section_scores import apply_section_scores
from app.services.learning_path_content import _clip


def _rubric(final_answer: str, *outcomes: str) -> SimpleNamespace:
    checkpoints = [
        SimpleNamespace(name="", expected_outcome=outcome, criteria=None)
        for outcome in outcomes
    ]
    return SimpleNamespace(final_answer=final_answer, checkpoints=checkpoints)


# --- #1: "Rút gọn biểu thức ..." was flagged as a stem without a task ---------------


def test_simplify_stem_is_a_task() -> None:
    reasons = check_question_quality(
        r"Rút gọn biểu thức $\sqrt{\frac{81 \cdot 16}{25}}$.", []
    )
    assert STEM_HAS_NO_TASK not in reasons


def test_stem_without_any_task_is_still_flagged() -> None:
    assert STEM_HAS_NO_TASK in check_question_quality("Biểu thức $A = 2x + 1$.", [])


# --- #2: rubric "A = 1√3 = 3" with finalAnswer 3√3 -------------------------------------


def test_rubric_with_false_equality_and_wrong_final_answer_is_rejected() -> None:
    issues = validate_rubric_consistency(
        _rubric(
            r"$A = 3\sqrt{3}$",
            r"$\sqrt{12} = 2\sqrt{3}$",
            r"$(2+3-4)\sqrt{3} = 1\sqrt{3}$",
            r"$A = 1\sqrt{3} = 3$",
        )
    )
    assert any("Đẳng thức sai" in issue for issue in issues)
    assert any("final_answer" in issue for issue in issues)


def test_consistent_rubric_passes() -> None:
    issues = validate_rubric_consistency(
        _rubric(
            r"$A = \sqrt{3}$", r"$\sqrt{12} = 2\sqrt{3}$", r"$A = 1\sqrt{3} = \sqrt{3}$"
        )
    )
    assert issues == []


def test_unicode_roots_are_compared_too() -> None:
    assert validate_rubric_consistency(_rubric("A = 3√3", "$A = √3$"))


def test_issues_carry_the_consistency_prefix() -> None:
    issues = validate_rubric_consistency(_rubric("$A = 3$", "$A = 1\\sqrt{3} = 3$"))
    assert issues
    assert all(issue.startswith(CONSISTENCY_PREFIX) for issue in issues)


def test_products_and_roundings_are_not_false_alarms() -> None:
    assert (
        validate_rubric_consistency(
            _rubric(
                r"$A = 6$",
                r"$2 \cdot 3 = 6$",
                r"$\sqrt{2} = 1,41$",
                r"$2.3 = 6$",
                r"$A = 6$",
            )
        )
        == []
    )


def test_answers_with_several_values_are_not_compared_with_the_last_step() -> None:
    rejected_root = _rubric(r"$x = 2$ (loại $x = -1$)", r"$x = -1$")
    two_parts = _rubric(r"a) $A = 2$; b) $x = 4$", r"$x = 4$")
    plus_minus = _rubric(r"$x = \pm 2$", r"$x = 2$")
    inequality = _rubric(r"$x \geq 3$", r"$x = 3$")
    for rubric in (rejected_root, two_parts, plus_minus, inequality):
        assert validate_rubric_consistency(rubric) == []


# --- #3: correct work, only the final step marked wrong -> not quick-approved ----------


def _step(status: StepEvaluationStatus, deduction: float = 0.0) -> StepEvaluation:
    return StepEvaluation(
        step_index=1,
        step_name="b",
        status=status,
        awarded_score=1.0 - deduction,
        max_score=1.0,
        deduction=deduction,
        feedback="ok",
    )


def test_only_last_step_wrong_is_detected() -> None:
    steps = [_step(StepEvaluationStatus.CORRECT)] * 3 + [
        _step(StepEvaluationStatus.LOGIC_ERROR, 1.0)
    ]
    assert _only_final_step_marked_wrong(steps)


def test_early_mistake_is_not_the_rubric_signal() -> None:
    steps = [
        _step(StepEvaluationStatus.CALCULATION_ERROR, 1.0),
        _step(StepEvaluationStatus.CONSEQUENTIAL_ERROR, 0.0),
        _step(StepEvaluationStatus.LOGIC_ERROR, 1.0),
    ]
    assert not _only_final_step_marked_wrong(steps)


def test_all_correct_is_not_flagged() -> None:
    assert not _only_final_step_marked_wrong([_step(StepEvaluationStatus.CORRECT)] * 3)


# --- #4: knowledge card "$ ext{√}f(x)$" ----------------------------------------------


def test_card_keeps_latex_commands_decoded_from_single_backslash_json() -> None:
    decoded = json.loads(r'"Điều kiện: $\text{√}f(x)$ và $\frac{1}{2}$, $\beta$"')
    assert _clip(decoded, 600) == r"Điều kiện: $\text{√}f(x)$ và $\frac{1}{2}$, $\beta$"


# --- #5: points printed in the file were ignored -----------------------------------


def test_points_beside_a_question_are_read() -> None:
    assert score_written_in_stem("Câu 3 (2,5 điểm). Rút gọn biểu thức") == 2.5
    assert score_written_in_stem("Câu 1 [2đ] Tính") == 2.0
    assert score_written_in_stem("Câu 1. Tính giá trị") is None


def test_structured_question_takes_points_from_stem_when_not_given() -> None:
    question = StructuredQuestion(
        stem="Câu 3 (6 điểm). Rút gọn A", question_type="essay"
    )
    assert question.score == 6.0
    explicit = StructuredQuestion(stem="Câu 1 (6 điểm)", score=2.0)
    assert explicit.score == 2.0
    assert StructuredQuestion(stem="Câu 2").model_dump()["score"] is None


def test_a_price_inside_the_problem_is_not_read_as_points() -> None:
    stem = "Câu 4. Một cửa hàng bán bút với giá mỗi chiếc (20đ) và vở (15đ). Tính tổng tiền."
    assert score_written_in_stem(stem) is None


def _block(text: str) -> DocumentBlock:
    return DocumentBlock(page_number=1, block_type=BlockType.TEXT, text=text)


def _question_at(block: DocumentBlock, stem: str) -> StructuredQuestion:
    return StructuredQuestion(stem=stem, source_block_ids=[block.block_id])


def test_points_per_question_from_the_section_heading() -> None:
    blocks = [
        _block("Phần I. Trắc nghiệm (mỗi câu 0,5 điểm)"),
        _block("Câu 1. Chọn đáp án đúng"),
        _block("Câu 2. Chọn đáp án đúng"),
        _block("Phần II. Tự luận (9 điểm)"),
        _block("Câu 3 (5 điểm). Rút gọn A"),
        _block("Câu 4. Giải phương trình"),
    ]
    questions = [
        _question_at(blocks[1], "Câu 1. Chọn đáp án đúng"),
        _question_at(blocks[2], "Câu 2. Chọn đáp án đúng"),
        _question_at(blocks[4], "Câu 3 (5 điểm). Rút gọn A"),
        _question_at(blocks[5], "Câu 4. Giải phương trình"),
    ]
    apply_section_scores(questions, blocks)
    assert [q.score for q in questions] == [0.5, 0.5, 5.0, 4.0]


def test_unscored_question_gets_a_share_of_what_is_left_of_ten() -> None:
    blocks = [
        _block("Câu 1 (4 điểm). Tính"),
        _block("Câu 2. Tính"),
        _block("Câu 3. Tính"),
    ]
    questions = [_question_at(b, b.text or "") for b in blocks]
    apply_section_scores(questions, blocks)
    assert [q.score for q in questions] == [4.0, 3.0, 3.0]


def test_document_without_any_points_is_left_alone() -> None:
    blocks = [_block("Câu 1. Tính"), _block("Câu 2. Tính")]
    questions = [_question_at(b, b.text or "") for b in blocks]
    apply_section_scores(questions, blocks)
    assert [q.score for q in questions] == [None, None]


# --- #2 on tuteclass.site: step 4 found A = √3, step 5 and finalAnswer said 3√3 ----------


def test_named_expression_with_two_values_across_steps_is_flagged() -> None:
    issues = validate_rubric_consistency(
        _rubric(
            r"$A = 3\sqrt{3}$",
            r"$\sqrt{12} = 2\sqrt{3}$, $\sqrt{27} = 3\sqrt{3}$, $\sqrt{48} = 4\sqrt{3}$",
            r"$A = 2\sqrt{3} + 3\sqrt{3} - 4\sqrt{3}$",
            r"$A = (2 + 3 - 4)\sqrt{3} = 1\sqrt{3} = \sqrt{3}$",
            r"$A = 3\sqrt{3}$",
        )
    )
    assert any("A ra hai giá trị khác nhau" in issue for issue in issues)


def test_named_expression_with_one_value_passes() -> None:
    rubric = _rubric(
        r"$A = \sqrt{3}$",
        r"$A = 2\sqrt{3} + 3\sqrt{3} - 4\sqrt{3}$",
        r"$A = (2 + 3 - 4)\sqrt{3} = 1\sqrt{3} = \sqrt{3}$",
        r"$A = \sqrt{3}$",
    )
    assert validate_rubric_consistency(rubric) == []


def test_values_for_different_inputs_are_not_a_contradiction() -> None:
    rubric = _rubric(
        r"a) $A = 3$; b) $A = 5$",
        r"Khi $x = 4$: $A = 3$",
        r"Khi $x = 9$: $A = 5$",
    )
    assert validate_rubric_consistency(rubric) == []


def test_sentence_starting_with_phan_is_not_a_section_heading() -> None:
    blocks = [
        _block("Phần I. Trắc nghiệm (mỗi câu 0,5 điểm)"),
        _block("Câu 1. Một mảnh vườn hình chữ nhật có diện tích 120 m2."),
        _block("Phần còn lại của mảnh vườn dùng để trồng rau. Tính diện tích đó."),
        _block("Câu 2. Tính căn bậc hai của 49."),
        _block("Câu 3. Tính 2 + 2."),
        _block("PHẦN TỰ LUẬN (6 điểm)"),
        _block("Câu 4. Rút gọn A"),
    ]
    questions = [_question_at(blocks[i], blocks[i].text or "") for i in (1, 3, 4, 6)]
    apply_section_scores(questions, blocks)
    assert [q.score for q in questions] == [0.5, 0.5, 0.5, 6.0]
