"""Deterministic checks for true/false claims and essay approximations."""

from app.services.assignment_generation.numeric_checks import (
    approx_values_mismatch,
    judge_true_false_statement,
)


def test_trig_and_dot_product_statements_match_the_arithmetic() -> None:
    assert judge_true_false_statement(r"$\tan 105^\circ< -3{,}7$.") is True
    assert judge_true_false_statement(r"$\cos 120^\circ=\dfrac{1}{2}$.") is False
    assert (
        judge_true_false_statement(
            r"Với $\vec u=(2;-3)$ và $\vec v=(5;4)$ thì $\vec u\cdot\vec v=-2$."
        )
        is True
    )
    assert (
        judge_true_false_statement(
            r"Với $\vec u=(2;-3)$ và $\vec v=(5;4)$ thì $\vec u$ vuông góc với $\vec v$."
        )
        is False
    )
    assert judge_true_false_statement("Hàm số đồng biến trên $(0;1)$.") is None


def test_approx_flags_only_a_readable_expression_past_the_tolerance() -> None:
    wrong = r"$AC=\dfrac{120\sin73^\circ}{\sin49^\circ}\approx 152.25\text{ m}$"
    close = r"$AC=\dfrac{120\sin73^\circ}{\sin49^\circ}\approx 152.05\text{ m}$"
    prose = "Độ rộng con sông khoảng một trăm mét."
    assert approx_values_mismatch(wrong) is True
    assert approx_values_mismatch(close) is False
    assert approx_values_mismatch(prose) is False
