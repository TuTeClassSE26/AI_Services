"""Unit tests for LLM review-and-fix cascade (no live OpenAI)."""

from __future__ import annotations

import pytest
from app.schemas.assignment_generation import (
    DifficultyDistribution,
    McqChoice,
    McqDraft,
    McqDraftWithSolution,
    QuestionDistribution,
    TeacherRequest,
    TrueFalseDraftWithSolution,
    TrueFalseStatementDraftWithVerdict,
    VerificationStatus,
)
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
from app.services.assignment_generation.blueprint import build_blueprint
from app.services.assignment_generation.llm_independent_verifier import (
    TrueFalseIndependentSolveResult,
    TrueFalseStatementVerdict,
)
from app.services.assignment_generation.llm_review_fix import (
    ESSAY_STEM_INVALID,
    LLM_REVIEW_FIX_FAILED,
    MISSING_CORRECT_CHOICE,
    MULTIPLE_VALID_CHOICES,
    EssayReviewFixResult,
    McqReviewFixResult,
)
from app.services.assignment_generation.numeric_checks import ESSAY_NUMERIC_MISMATCH
from app.services.assignment_generation.quality_gate import FORM_REASONS
from app.services.assignment_generation.verification_cascade import (
    verify_essay_cascade,
    verify_mcq_cascade,
    verify_true_false_cascade,
)
from app.services.essay_grading.rubric_generator import GeneratedRubricResult
from pydantic import BaseModel


def _mcq_slot():
    return build_blueprint(
        TeacherRequest.model_validate(
            {
                "subject": "Toán",
                "grade": 10,
                "topics": ["quadratic_equation"],
                "question_count": 1,
                "question_distribution": QuestionDistribution(
                    mcq=1, true_false=0, essay=0
                ),
                "difficulty_distribution": DifficultyDistribution(
                    easy=1, medium=0, hard=0
                ),
                "total_score": 1,
            }
        )
    )[0]


def _true_false_slot():
    return build_blueprint(
        TeacherRequest.model_validate(
            {
                "subject": "Toán",
                "grade": 10,
                "topics": ["quadratic_equation"],
                "question_count": 1,
                "question_distribution": QuestionDistribution(
                    mcq=0, true_false=1, essay=0
                ),
                "difficulty_distribution": DifficultyDistribution(
                    easy=1, medium=0, hard=0
                ),
                "total_score": 1,
            }
        )
    )[0]


def _essay_slot():
    return build_blueprint(
        TeacherRequest.model_validate(
            {
                "subject": "Toán",
                "grade": 10,
                "topics": ["quadratic_equation"],
                "question_count": 1,
                "question_distribution": QuestionDistribution(
                    mcq=0, true_false=0, essay=1
                ),
                "difficulty_distribution": DifficultyDistribution(
                    easy=1, medium=0, hard=0
                ),
                "total_score": 1,
            }
        )
    )[0]


class _MockLLM:
    def __init__(self, response: BaseModel) -> None:
        self.response = response
        self.calls = 0
        self.last_user = ""

    async def create_structured_completion(
        self,
        messages: list[dict[str, object]],
        response_model: type[BaseModel],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> BaseModel:
        del response_model, model, temperature
        self.calls += 1
        content = messages[-1]["content"]
        assert isinstance(content, str)
        self.last_user = content
        return self.response


def _choices() -> list[McqChoice]:
    return [
        McqChoice(label="A", content="x = 1, 6"),
        McqChoice(label="B", content="x = 2, 3"),
        McqChoice(label="C", content="x = -2, -3"),
        McqChoice(label="D", content="Vô nghiệm"),
    ]


@pytest.mark.asyncio
async def test_sympy_pass_does_not_call_llm() -> None:
    llm = _MockLLM(
        McqReviewFixResult(
            is_correct=True,
            stem="unused",
            choices=_choices(),
            solution="…",
            model_answer="A",
        )
    )
    result = await verify_mcq_cascade(
        llm,
        _mcq_slot(),
        McqDraft(
            stem="Nghiệm của phương trình x^2 - 5x + 6 = 0 là:",
            choices=_choices(),
        ),
        [],
        use_llm=True,
        use_sympy=True,
    )
    assert llm.calls == 0
    assert result.verification_status == VerificationStatus.PASSED
    assert result.correct_labels == ["B"]


@pytest.mark.asyncio
async def test_review_fix_keeps_correct_item() -> None:
    llm = _MockLLM(
        McqReviewFixResult(
            is_correct=True,
            stem="Nghiệm của phương trình x^2 - 5x + 6 = 0 là:",
            choices=_choices(),
            solution="(x-2)(x-3)=0",
            model_answer="B",
            valid_choice_labels=["B"],
            notes="ok",
        )
    )
    result = await verify_mcq_cascade(
        llm,
        _mcq_slot(),
        McqDraftWithSolution(
            stem="Nghiệm của phương trình x^2 - 5x + 6 = 0 là:",
            choices=_choices(),
            solution="old",
            model_answer="B",
        ),
        [],
        use_llm=True,
        use_sympy=False,
    )
    assert llm.calls == 1
    assert "Claimed model_answer" in llm.last_user
    assert result.correct_labels == ["B"]
    assert result.verification_status == VerificationStatus.PASSED
    assert result.reject_reasons == []


@pytest.mark.asyncio
async def test_review_fix_correct_item_does_not_need_the_question_body() -> None:
    llm = _MockLLM(McqReviewFixResult(is_correct=True, valid_choice_labels=["B"]))
    result = await verify_mcq_cascade(
        llm,
        _mcq_slot(),
        McqDraftWithSolution(
            stem="Nghiệm của phương trình x^2 - 5x + 6 = 0 là:",
            choices=_choices(),
            solution="(x-2)(x-3)=0",
            model_answer="B",
        ),
        [],
        use_llm=True,
        use_sympy=False,
    )
    assert "Leave stem, choices, solution, model_answer" in llm.last_user
    assert result.verification_status == VerificationStatus.PASSED
    assert result.correct_labels == ["B"]
    assert result.stem == "Nghiệm của phương trình x^2 - 5x + 6 = 0 là:"
    assert result.solution == "(x-2)(x-3)=0"
    assert result.choices[0].content == "x = 1, 6"


@pytest.mark.asyncio
async def test_review_fix_replaces_wrong_item() -> None:
    fixed_choices = [
        McqChoice(label="A", content="4x-5y-22=0"),
        McqChoice(label="B", content="4x-5y-23=0"),
        McqChoice(label="C", content="5x+4y-7=0"),
        McqChoice(label="D", content="4x+5y-2=0"),
    ]
    llm = _MockLLM(
        McqReviewFixResult(
            is_correct=False,
            stem="Viết PT đường thẳng qua M(3;-2) song song d: 4x-5y+7=0.",
            choices=fixed_choices,
            solution="c'=-22 → A",
            model_answer="A",
            valid_choice_labels=["A"],
            notes="fixed missing correct choice",
        )
    )
    result = await verify_mcq_cascade(
        llm,
        _mcq_slot(),
        McqDraftWithSolution(
            stem="Viết PT đường thẳng qua M(3;-2) song song d: 4x-5y+7=0.",
            choices=[
                McqChoice(label="A", content="4x-5y+1=0"),
                McqChoice(label="B", content="4x-5y-23=0"),
                McqChoice(label="C", content="5x+4y-7=0"),
                McqChoice(label="D", content="4x+5y-2=0"),
            ],
            solution="wrong",
            model_answer="B",
        ),
        [],
        use_llm=True,
        use_sympy=False,
    )
    assert result.verification_status == VerificationStatus.PASSED
    assert result.correct_labels == ["A"]
    assert result.model_answer == "A"
    assert result.choices[0].content == "4x-5y-22=0"
    assert result.reject_reasons == []


@pytest.mark.asyncio
async def test_review_fix_invalid_label_needs_review() -> None:
    llm = _MockLLM(
        McqReviewFixResult(
            is_correct=False,
            stem="Chọn mô tả đúng?",
            choices=[
                McqChoice(label="A", content="Một"),
                McqChoice(label="B", content="Hai"),
            ],
            solution="…",
            model_answer="Z",
        )
    )
    result = await verify_mcq_cascade(
        llm,
        _mcq_slot(),
        McqDraft(
            stem="Chọn mô tả đúng?",
            choices=[
                McqChoice(label="A", content="Một"),
                McqChoice(label="B", content="Hai"),
                McqChoice(label="C", content="Ba"),
                McqChoice(label="D", content="Bốn"),
            ],
        ),
        [],
        use_llm=True,
        use_sympy=False,
    )
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert LLM_REVIEW_FIX_FAILED in result.reject_reasons


@pytest.mark.asyncio
async def test_use_llm_false_skips_review_fix() -> None:
    llm = _MockLLM(
        McqReviewFixResult(
            is_correct=True,
            stem="x",
            choices=_choices(),
            solution="…",
            model_answer="A",
        )
    )
    draft = McqDraft(
        stem="Chọn mô tả đúng?",
        choices=[
            McqChoice(label="A", content="Một"),
            McqChoice(label="B", content="Hai"),
            McqChoice(label="C", content="Ba"),
            McqChoice(label="D", content="Bốn"),
        ],
    )
    result = await verify_mcq_cascade(
        llm, _mcq_slot(), draft, [], use_llm=False, use_sympy=False
    )
    assert llm.calls == 0
    assert result.verification_status == VerificationStatus.PASSED


@pytest.mark.asyncio
async def test_essay_review_fix_corrects_final_answer() -> None:
    llm = _MockLLM(
        EssayReviewFixResult(
            is_correct=False,
            final_answer="p=1, F(1/2;0), x=-1/2",
            notes="A(8,-4) => 16=16p => p=1",
        )
    )
    rubric = GeneratedRubricResult(
        question_id="generated-1",
        raw_problem="Cho parabol y^2=2px qua A(8,-4). Tìm p.",
        final_answer="p=8",
        solution_method=SolutionMethod(
            method_id="M01",
            method_name="Cách chính",
            checkpoints=[
                SemanticCheckpoint(step_order=1, name="Bước 1", expected_outcome="p=8"),
            ],
        ),
        common_pitfalls=[],
    )
    result = await verify_essay_cascade(
        llm,
        _essay_slot(),
        "Cho parabol y^2=2px qua A(8,-4). Tìm p.",
        rubric,
        [],
        use_llm=True,
        use_sympy=False,
    )
    assert llm.calls == 1
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert result.final_answer == "p=1, F(1/2;0), x=-1/2"
    assert result.reject_reasons == []


@pytest.mark.asyncio
async def test_essay_stem_invalid_needs_review_keeps_original_answer() -> None:
    llm = _MockLLM(
        EssayReviewFixResult(
            is_correct=False,
            stem_invalid=True,
            final_answer="không có giao điểm",
            notes="stem asks for A that does not exist",
        )
    )
    original = "A(1;2)"
    rubric = GeneratedRubricResult(
        question_id="generated-1",
        raw_problem="Tìm giao điểm A của hai đường thẳng song song.",
        final_answer=original,
        solution_method=SolutionMethod(
            method_id="M01",
            method_name="Cách chính",
            checkpoints=[
                SemanticCheckpoint(
                    step_order=1, name="Bước 1", expected_outcome=original
                ),
            ],
        ),
        common_pitfalls=[],
    )
    result = await verify_essay_cascade(
        llm,
        _essay_slot(),
        "Tìm giao điểm A của hai đường thẳng song song.",
        rubric,
        [],
        use_llm=True,
        use_sympy=False,
    )
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert ESSAY_STEM_INVALID in result.reject_reasons
    assert ESSAY_STEM_INVALID in FORM_REASONS
    assert result.final_answer == original
    assert result.stem == "Tìm giao điểm A của hai đường thẳng song song."


@pytest.mark.asyncio
async def test_mcq_multiple_valid_choices_rejected() -> None:
    choices = [
        McqChoice(label="A", content="y=2x+1"),
        McqChoice(label="B", content="y=x"),
        McqChoice(label="C", content="y=2x-1"),
        McqChoice(label="D", content="không đủ dữ kiện"),
    ]
    llm = _MockLLM(
        McqReviewFixResult(
            is_correct=True,
            stem="Phương trình nào đi qua M(1;3)?",
            choices=choices,
            solution="picked D",
            model_answer="D",
            valid_choice_labels=["A", "C"],
            notes="A and C both through M",
        )
    )
    result = await verify_mcq_cascade(
        llm,
        _mcq_slot(),
        McqDraftWithSolution(
            stem="Phương trình nào đi qua M(1;3)?",
            choices=choices,
            solution="…",
            model_answer="D",
        ),
        [],
        use_llm=True,
        use_sympy=False,
    )
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert MULTIPLE_VALID_CHOICES in result.reject_reasons
    assert MULTIPLE_VALID_CHOICES in FORM_REASONS


@pytest.mark.asyncio
async def test_mcq_missing_correct_choice_rejected() -> None:
    choices = [
        McqChoice(label="A", content="1"),
        McqChoice(label="B", content="2"),
        McqChoice(label="C", content="3"),
        McqChoice(label="D", content="4"),
    ]
    llm = _MockLLM(
        McqReviewFixResult(
            is_correct=False,
            stem="2+2=?",
            choices=choices,
            solution="answer is 4 but D is wrong content",
            model_answer="D",
            valid_choice_labels=[],
            notes="no valid choice",
        )
    )
    result = await verify_mcq_cascade(
        llm,
        _mcq_slot(),
        McqDraft(stem="2+2=?", choices=choices),
        [],
        use_llm=True,
        use_sympy=False,
    )
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert MISSING_CORRECT_CHOICE in result.reject_reasons
    assert MISSING_CORRECT_CHOICE in FORM_REASONS


@pytest.mark.asyncio
async def test_mcq_review_omits_curriculum_reference() -> None:
    choices = [
        McqChoice(label="A", content="(4;0)"),
        McqChoice(label="B", content="(2;0)"),
        McqChoice(label="C", content="(8;0)"),
        McqChoice(label="D", content="(1;0)"),
    ]
    llm = _MockLLM(
        McqReviewFixResult(
            is_correct=True,
            stem="Cho parabol $y^2=8x$. Tiêu điểm là:",
            choices=choices,
            solution="y^2=2px => 2p=8 => p=4 => F(p/2;0)=(2;0)",
            model_answer="B",
            valid_choice_labels=["B"],
            notes="VN form",
        )
    )
    result = await verify_mcq_cascade(
        llm,
        _mcq_slot(),
        McqDraftWithSolution(
            stem="Cho parabol $y^2=8x$. Tiêu điểm là:",
            choices=choices,
            solution="wrong convention used (4;0)",
            model_answer="A",
        ),
        [],
        use_llm=True,
        use_sympy=False,
    )
    assert "Curriculum / reference knowledge" not in llm.last_user
    assert "y^2=2px" not in llm.last_user
    assert result.verification_status == VerificationStatus.PASSED
    assert result.correct_labels == ["B"]
    assert result.model_answer == "B"


@pytest.mark.asyncio
async def test_true_false_numeric_check_overrides_flipped_verdict() -> None:
    llm = _MockLLM(
        TrueFalseIndependentSolveResult(
            statements=[
                TrueFalseStatementVerdict(id="a", is_correct=False),
                TrueFalseStatementVerdict(id="c", is_correct=False),
            ],
            notes="dot=-2; tan105≈-3.732<-3.7",
        )
    )
    result = await verify_true_false_cascade(
        llm,
        _true_false_slot(),
        TrueFalseDraftWithSolution(
            stem="Xét các mệnh đề sau.",
            solution="Cả hai mệnh đề đúng.",
            statements=[
                TrueFalseStatementDraftWithVerdict(
                    id="a",
                    content=(
                        r"Với $\vec u=(2;-3)$ và $\vec v=(5;4)$ thì "
                        r"$\vec u\cdot\vec v=-2$."
                    ),
                    model_is_correct=True,
                ),
                TrueFalseStatementDraftWithVerdict(
                    id="c",
                    content=r"$\tan 105^\circ< -3{,}7$.",
                    model_is_correct=True,
                ),
            ],
        ),
        [],
        use_llm=True,
        use_sympy=False,
    )
    assert result.verification_status == VerificationStatus.PASSED
    assert [item.is_correct for item in result.statements] == [True, True]


@pytest.mark.asyncio
async def test_essay_bad_approximation_needs_review() -> None:
    answer = r"$AC=\dfrac{120\sin73^\circ}{\sin49^\circ}\approx 152.25\text{ m}$"
    llm = _MockLLM(
        EssayReviewFixResult(is_correct=True, final_answer=answer, notes="ok")
    )
    rubric = GeneratedRubricResult(
        question_id="generated-1",
        raw_problem="Tính AC.",
        final_answer=answer,
        solution_method=SolutionMethod(
            method_id="M01",
            method_name="Cách chính",
            checkpoints=[
                SemanticCheckpoint(step_order=1, name="Bước 1", expected_outcome="AC"),
            ],
        ),
        common_pitfalls=[],
    )
    result = await verify_essay_cascade(
        llm,
        _essay_slot(),
        "Tính độ dài AC.",
        rubric,
        [],
        use_llm=True,
        use_sympy=False,
    )
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert ESSAY_NUMERIC_MISMATCH in result.reject_reasons
    assert "152.25" in result.final_answer


@pytest.mark.asyncio
async def test_true_false_verifier_wins_conflict_without_warning() -> None:
    llm = _MockLLM(
        TrueFalseIndependentSolveResult(
            statements=[
                TrueFalseStatementVerdict(id="a", is_correct=False),
                TrueFalseStatementVerdict(id="b", is_correct=True),
            ],
        )
    )
    result = await verify_true_false_cascade(
        llm,
        _true_false_slot(),
        TrueFalseDraftWithSolution(
            stem="Một chiếc thang dài 5 m tựa vào tường.",
            solution="Xét từng mệnh đề.",
            statements=[
                TrueFalseStatementDraftWithVerdict(
                    id="a",
                    content="Khoảng cách lớn nhất là 3 m.",
                    model_is_correct=True,
                ),
                TrueFalseStatementDraftWithVerdict(
                    id="b", content="Góc nhỏ nhất là 53 độ.", model_is_correct=True
                ),
            ],
        ),
        [],
        use_llm=True,
        use_sympy=False,
    )
    assert result.verification_status == VerificationStatus.PASSED
    assert result.reject_reasons == []
    assert [item.is_correct for item in result.statements] == [False, True]
    assert [item.model_is_correct for item in result.statements] == [True, True]
