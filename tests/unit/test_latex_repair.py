"""Repair bare and corrupted LaTeX on generated exam text."""

from app.schemas.assignment_generation import (
    Difficulty,
    GeneratedEssay,
    GeneratedMcq,
    McqChoice,
    VerificationStatus,
)
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
from app.services.assignment_generation.latex_repair import (
    repair_generated_item,
    repair_generation_latex,
)


def test_bare_sqrt_choice_is_wrapped_and_keeps_the_unit() -> None:
    assert repair_generation_latex(r"2\sqrt{13} cm") == r"$2\sqrt{13}$ cm"
    assert repair_generation_latex(r"\sqrt{74} cm") == r"$\sqrt{74}$ cm"


def test_bare_solution_wraps_the_equation_only() -> None:
    solution = (
        "Gọi cạnh đối diện với góc A là a. Áp dụng định lí côsin:\n\n"
        r"a^2 = 6^2 + 8^2 - 2\cdot 6\cdot 8\cdot \cos 60^\circ = 52."
        "\n\n"
        r"Suy ra a = \sqrt{52} = 2\sqrt{13} cm. Chọn A."
    )

    repaired = repair_generation_latex(solution)

    assert r"$a^2 = 6^2 + 8^2 - 2\cdot 6\cdot 8\cdot \cos 60^\circ = 52$." in repaired
    assert r"Suy ra $a = \sqrt{52} = 2\sqrt{13}$ cm. Chọn A." in repaired
    assert "định lí côsin" in repaired


def test_control_character_restores_overrightarrow_inside_dollars() -> None:
    stem = "Ba lực $\u001coverrightarrow{F_1},\u001coverrightarrow{F_2}$ cùng tác dụng lên $A$."

    assert repair_generation_latex(stem) == (
        r"Ba lực $\overrightarrow{F_1},\overrightarrow{F_2}$ cùng tác dụng lên $A$."
    )


def test_bare_final_answer_wraps_each_line() -> None:
    answer = (
        r"|\overrightarrow{F_2}|=18(\sqrt3+1)\,\mathrm{N}"
        "\n"
        r"|\overrightarrow{F_3}|=9(3\sqrt2+\sqrt6)\,\mathrm{N}"
    )

    assert repair_generation_latex(answer) == (
        r"$|\overrightarrow{F_2}|=18(\sqrt3+1)\,\mathrm{N}$"
        "\n"
        r"$|\overrightarrow{F_3}|=9(3\sqrt2+\sqrt6)\,\mathrm{N}$"
    )


def test_backslash_space_before_a_variable_becomes_a_space() -> None:
    assert repair_generation_latex(r"\(m=0,\ n=6\)") == r"\(m=0, n=6\)"
    assert repair_generation_latex(r"$m=0,\ n=6$") == r"$m=0, n=6$"


def test_spaced_command_name_is_joined_inside_math() -> None:
    assert repair_generation_latex(r"$\ frac{1}{2}$") == r"$\frac{1}{2}$"


def test_backslash_space_before_a_segment_or_unit_is_not_joined() -> None:
    choice = r"$AB=5\text{ cm},\ AC=5\sqrt{3}\text{ cm}$"
    assert repair_generation_latex(choice) == (
        r"$AB=5\text{ cm}, AC=5\sqrt{3}\text{ cm}$"
    )
    assert repair_generation_latex(r"$S=12\ cm^2$") == r"$S=12 cm^2$"


def test_delimited_formula_stays_unchanged() -> None:
    stem = r"Tính $P=\sin 150^\circ+\cos 120^\circ-\tan 135^\circ$."
    choice = r"$6\sqrt{3}$"
    assert repair_generation_latex(stem) == stem
    assert repair_generation_latex(choice) == choice
    assert repair_generation_latex(stem) == repair_generation_latex(
        repair_generation_latex(stem)
    )


def test_generated_mcq_repairs_choices_and_solution() -> None:
    question = GeneratedMcq(
        sequence=3,
        stem="Dựa vào hình đã cho, hãy tính độ dài cạnh.",
        difficulty=Difficulty.MEDIUM,
        score=1,
        verification_status=VerificationStatus.PASSED,
        choices=[
            McqChoice(label="A", content=r"2\sqrt{13} cm"),
            McqChoice(label="B", content=r"\sqrt{74} cm"),
            McqChoice(label="C", content="6 cm"),
            McqChoice(label="D", content="8 cm"),
        ],
        solution=r"Suy ra a = \sqrt{52} = 2\sqrt{13} cm. Chọn A.",
        model_answer="A",
        correct_labels=["A"],
    )

    repaired = repair_generated_item(question)

    assert isinstance(repaired, GeneratedMcq)
    assert repaired.choices[0].content == r"$2\sqrt{13}$ cm"
    assert repaired.choices[1].content == r"$\sqrt{74}$ cm"
    assert repaired.choices[2].content == "6 cm"
    assert repaired.solution == r"Suy ra $a = \sqrt{52} = 2\sqrt{13}$ cm. Chọn A."
    assert repaired.model_answer == "A"


def test_essay_repairs_the_stem_and_checkpoint_text() -> None:
    question = GeneratedEssay(
        sequence=4,
        stem="Ba lực $\u001coverrightarrow{F_1}$ giữ chất điểm đứng yên.",
        difficulty=Difficulty.HARD,
        score=1,
        verification_status=VerificationStatus.PASSED,
        solution_method=SolutionMethod(
            method_id="M01",
            method_name="Cân bằng lực",
            is_primary=True,
            checkpoints=[
                SemanticCheckpoint(
                    step_order=1,
                    name="Kết luận",
                    expected_outcome=r"|\overrightarrow{F_2}|=18(\sqrt3+1)\,\mathrm{N}",
                )
            ],
        ),
        final_answer=r"\(m=0,\ n=6\)",
        common_pitfalls=[r"Sai dấu của \overrightarrow{F_3}."],
    )

    repaired = repair_generated_item(question)

    assert isinstance(repaired, GeneratedEssay)
    assert repaired.stem == r"Ba lực $\overrightarrow{F_1}$ giữ chất điểm đứng yên."
    assert repaired.final_answer == r"\(m=0, n=6\)"
    assert repaired.common_pitfalls == [r"Sai dấu của $\overrightarrow{F_3}$."]
    assert repaired.solution_method.checkpoints[0].expected_outcome == (
        r"$|\overrightarrow{F_2}|=18(\sqrt3+1)\,\mathrm{N}$"
    )


def test_latex_space_outside_math_becomes_a_plain_space():
    # Stored AI answer key: the "\ " after "a)" was shown to the teacher as a backslash.
    text = r"a)\ $6\sqrt{5}$" "\n\n" r"c)\ $A=5\sqrt{3},$\ $B=6\sqrt{2},$\ A>B"

    assert repair_generation_latex(text) == (
        r"a) $6\sqrt{5}$" "\n\n" r"c) $A=5\sqrt{3},$ $B=6\sqrt{2},$ A>B"
    )


def test_latex_line_break_outside_math_is_kept():
    text = r"dòng một \\ dòng hai"

    assert repair_generation_latex(text) == text
