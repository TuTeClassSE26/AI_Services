"""Review-sheet text remains readable without changing source fixtures."""

from tools.acceptance_contact_sheets import _review_text


def test_review_text_displays_common_math_notation() -> None:
    source = r"$\overrightarrow{AB}$, $\widehat A=60^\circ$, $\frac{1}{3}\sqrt{3}$"

    assert _review_text(source) == "vectơ AB, góc A=60°, 1/3√(3)"


def test_review_text_displays_set_notation() -> None:
    source = r"$A\cup B$, $(-\infty,3)$, $x\le2$"

    assert _review_text(source) == "A∪ B, (-∞,3), x≤2"
