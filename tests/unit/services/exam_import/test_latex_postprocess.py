"""Tests for light LaTeX post-process."""

from uuid import uuid4

from app.schemas.exam_imports import BlockType, DocumentBlock, StructuredQuestion
from app.services.exam_import.latex_postprocess import apply_latex_postprocess


def test_unwrap_not_formula_letter_in_stem() -> None:
    blocks = [
        DocumentBlock(
            block_id=uuid4(),
            page_number=1,
            block_type=BlockType.FORMULA,
            text="y",
            metadata={"formula_decision": "not_formula", "chosen_latex": "y"},
        )
    ]
    question = StructuredQuestion(
        sequence=1,
        stem=r"Một trạm $y$ tế và $\mathbf{y}$",
        source_block_ids=[blocks[0].block_id],
    )
    fixed = apply_latex_postprocess([question], blocks)
    assert "$y$" not in fixed[0].stem
    assert "y tế" in fixed[0].stem


def test_bare_exponent_grouping() -> None:
    question = StructuredQuestion(
        sequence=1, stem="Nghiệm $2^x+3$", source_block_ids=[]
    )
    fixed = apply_latex_postprocess([question], [])
    assert "2^{x+3}" in fixed[0].stem


def test_normalize_mcq_choice_equals() -> None:
    from app.schemas.exam_imports import QuestionChoice

    question = StructuredQuestion(
        sequence=1,
        stem="Câu 1",
        choices=[
            QuestionChoice(label="A", content="A. $D=1$"),
            QuestionChoice(label="B", content="B. $D=2$"),
            QuestionChoice(label="C", content="C. $3$"),
        ],
        source_block_ids=[],
    )
    fixed = apply_latex_postprocess([question], [])
    assert fixed[0].choices[2].content == "C. $D=3$"
