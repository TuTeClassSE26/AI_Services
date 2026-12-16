from app.core.latex_escapes import restore_latex_escapes, restore_latex_in_model
from pydantic import BaseModel


def test_restores_ne_inside_inline_math() -> None:
    assert restore_latex_escapes("Giải $3x-5\ne 4x$.") == r"Giải $3x-5\ne 4x$."


def test_restores_other_control_characters() -> None:
    broken = "$2\times 3 = \frac{12}{2}$ và $\beta \right)$"
    assert (
        restore_latex_escapes(broken)
        == r"$2\times 3 = \frac{12}{2}$ và $\beta \right)$"
    )


def test_keeps_real_newlines() -> None:
    text = "d) $x$\ne) Tính $y$"
    assert restore_latex_escapes(text) == text
    display = "$$\nu = 2x\n$$"
    assert restore_latex_escapes(display) == display


def test_walks_nested_models() -> None:
    class Item(BaseModel):
        content: str

    class Draft(BaseModel):
        items: list[Item]

    fixed = restore_latex_in_model(Draft(items=[Item(content="$a\neq b$")]))
    assert fixed.items[0].content == r"$a\neq b$"
