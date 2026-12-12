"""OCR reads a plain "√(x − 3)" / "√12" as an empty root followed by its argument."""

import pytest
from app.schemas.exam_imports import QuestionChoice, StructuredQuestion
from app.services.exam_import.latex_postprocess import apply_latex_postprocess
from app.services.exam_import.sqrt_repair import (
    repair_empty_roots,
    repair_question_roots,
)


@pytest.mark.parametrize(
    ("ocr", "expected"),
    [
        # Seen on tuteclass.site (test report AI-03).
        (
            r"Điều kiện xác định của biểu thức $\sqrt{ }(\mathrm{x}-3)$ là:",
            r"Điều kiện xác định của biểu thức $\sqrt{\mathrm{x}-3}$ là:",
        ),
        (
            r"Rút gọn biểu thức $A=\sqrt{ } 12+\sqrt{ } 27-\sqrt{ } 48$.",
            r"Rút gọn biểu thức $A=\sqrt{12}+\sqrt{27}-\sqrt{48}$.",
        ),
        (r"$\sqrt{}x$", r"$\sqrt{x}$"),
        (r"$\sqrt{ }\mathrm{x}+1$", r"$\sqrt{\mathrm{x}}+1$"),
        (r"$\sqrt{ }{2x+1}$", r"$\sqrt{2x+1}$"),
        (r"$\sqrt{ }\left(x+1\right)$", r"$\sqrt{x+1}$"),
        (r"$\sqrt{ }(1+\sqrt{ } 2)$", r"$\sqrt{1+\sqrt{2}}$"),
        (r"$\sqrt{ } 2,25$", r"$\sqrt{2,25}$"),
    ],
)
def test_empty_root_takes_its_argument(ocr: str, expected: str) -> None:
    assert repair_empty_roots(ocr) == expected


@pytest.mark.parametrize(
    "text",
    [
        r"$\sqrt{3}+\sqrt{x-1}$",
        r"$\sqrt[3]{8}$",
        r"Dấu căn trống $\sqrt{ }$",
        r"$\sqrt{ }(x-3$",
        "Không có công thức",
        "",
    ],
)
def test_other_text_is_left_alone(text: str) -> None:
    assert repair_empty_roots(text) == text


def test_questions_are_repaired_in_stem_and_choices() -> None:
    question = StructuredQuestion(
        stem=r"Điều kiện xác định của $\sqrt{ }(\mathrm{x}-3)$ là:",
        choices=[
            QuestionChoice(label="A", content=r"$\sqrt{ } 4$"),
            QuestionChoice(label="B", content=r"$x \geq 3$"),
        ],
    )
    (fixed,) = repair_question_roots([question])
    assert fixed.stem == r"Điều kiện xác định của $\sqrt{\mathrm{x}-3}$ là:"
    assert [c.content for c in fixed.choices] == [r"$\sqrt{4}$", r"$x \geq 3$"]


def test_llm_path_postprocess_repairs_roots_too() -> None:
    question = StructuredQuestion(stem=r"Rút gọn $A=\sqrt{ } 12+\sqrt{ } 27$.")
    (fixed,) = apply_latex_postprocess([question], [])
    assert fixed.stem == r"Rút gọn $A=\sqrt{12}+\sqrt{27}$."


@pytest.mark.parametrize(
    ("ocr", "expected"),
    [
        (r"$\sqrt{ } \frac{1}{2}$", r"$\sqrt{\frac{1}{2}}$"),
        (r"$\sqrt{ }\dfrac{x}{3}+1$", r"$\sqrt{\dfrac{x}{3}}+1$"),
        (r"$\sqrt{ }\frac{1}{2$", r"$\sqrt{ }\frac{1}{2$"),
    ],
)
def test_commands_with_several_arguments_go_inside_whole(
    ocr: str, expected: str
) -> None:
    assert repair_empty_roots(ocr) == expected
