"""Figure-data questions whose key disagrees with the hidden figure (job 374fe45b, Grade 10 vectors)."""

from __future__ import annotations

import pytest
from app.schemas.assignment_generation import (
    DifficultyDistribution,
    GeneratedMcq,
    GeneratedTrueFalse,
    QuestionDistribution,
    TeacherRequest,
    TrueFalseDraftWithSolution,
    TrueFalseStatementDraftWithVerdict,
    VerificationStatus,
)
from app.services.assignment_generation.blueprint import build_blueprint
from app.services.assignment_generation.figure_checks import (
    FIGURE_ANSWER_MISMATCH,
    STEM_REFERENCES_HIDDEN_DATA,
    check_figure_answer,
    stem_references_hidden_data,
)
from app.services.assignment_generation.figure_first import with_figure_data
from app.services.assignment_generation.figures.claims import judge_figure_claim
from app.services.assignment_generation.figures.measure import figure_points
from app.services.assignment_generation.llm_independent_verifier import (
    LLM_VERIFIER_CONFLICT,
    TrueFalseIndependentSolveResult,
    TrueFalseStatementVerdict,
)
from app.services.assignment_generation.verification_cascade import (
    verify_true_false_cascade,
)
from pydantic import BaseModel

SOURCE_1 = (
    "Trong mặt phẳng Oxy, cho các điểm A(1; 2), B(4; 6), C(5; 1). Vẽ tam giác ABC. "
    "Vẽ đường thẳng BC. Lấy H là chân đường cao kẻ từ A xuống BC. Lấy M là trung điểm của BC. "
    "Lấy D là điểm đối xứng của A qua M. Vẽ các đoạn thẳng AH, BC, AD, HD. Vẽ các vectơ BC và HD."
)
SOURCE_2 = (
    "Trong mặt phẳng Oxy, cho các điểm A(1; 2), B(4; 6), C(5; 1). Vẽ tam giác ABC. "
    "Vẽ đường thẳng BC. Lấy H là chân đường cao kẻ từ A xuống BC. Lấy M là trung điểm của BC. "
    "Lấy G là trọng tâm tam giác ABC. Lấy D sao cho vectơ AD = vectơ AB + vectơ AC. "
    "Vẽ các đoạn thẳng AH, BC, AD, AM, BG, CG, HD. Vẽ các vectơ AB, AC, AD, HD."
)
SOURCE_3 = (
    "Trong mặt phẳng Oxy, cho các điểm A(1;2), B(4;6), C(5;1). Vẽ tam giác ABC. "
    "Lấy M là trung điểm của BC. Lấy D là điểm đối xứng của A qua M. "
    "Dựng vectơ AN = 2 vectơ BC để xác định điểm N. Lấy K là trung điểm của DN. "
    "Vẽ các đoạn thẳng BC, AD, AN, DN, MK, AK. Vẽ các vectơ BC, AN, AM, AK."
)


def _base(sequence: int, source: str) -> dict[str, object]:
    return {
        "sequence": sequence,
        "difficulty": "very_hard",
        "score": 3.33,
        "verificationStatus": "passed",
        "rejectReasons": [],
        "visualRole": "data",
        "figureSource": source,
    }


def _case_1() -> GeneratedMcq:
    return GeneratedMcq.model_validate(
        {
            **_base(1, SOURCE_1),
            "stem": "Quan sát hình vẽ bên, hãy chọn mệnh đề đúng về hai vectơ đã được biểu diễn trên hình.",
            "choices": [
                {
                    "label": "A",
                    "content": "$\\overrightarrow{HD}=\\dfrac{1}{2}\\overrightarrow{BC}$",
                },
                {
                    "label": "B",
                    "content": "$\\overrightarrow{HD}=\\overrightarrow{BC}$",
                },
                {
                    "label": "C",
                    "content": "$\\overrightarrow{HD}=-\\dfrac{1}{2}\\overrightarrow{BC}$",
                },
                {
                    "label": "D",
                    "content": "$\\overrightarrow{HD}\\perp\\overrightarrow{BC}$",
                },
            ],
            "correctLabels": ["A"],
            "modelAnswer": "A",
        }
    )


def _case_2() -> GeneratedMcq:
    return GeneratedMcq.model_validate(
        {
            **_base(2, SOURCE_2),
            "stem": (
                "Trong hình vẽ, gọi H là chân đường cao kẻ từ đỉnh A xuống cạnh đối diện và D là "
                "điểm được xác định bởi hệ thức vectơ đã cho. Tính độ dài đoạn thẳng HD."
            ),
            "choices": [
                {"label": "A", "content": "2"},
                {"label": "B", "content": "2√2"},
                {"label": "C", "content": "4"},
                {"label": "D", "content": "5√442/26"},
            ],
            "correctLabels": ["D"],
            "modelAnswer": "D",
        }
    )


_STATEMENTS_3 = [
    ("a", "Điểm D có tọa độ là (8;5).", True, True),
    ("b", "Điểm N có tọa độ là (3;-8).", False, True),
    ("c", "Ta có vectơ AK = 2 vectơ AM - 5/2 vectơ BC.", False, True),
    (
        "d",
        "Diện tích tam giác AMN bằng 19 và đồng thời DK song song với BC.",
        False,
        False,
    ),
]
_STEM_3 = (
    "Trong mặt phẳng Oxy, xét hình vẽ đã cho. Hãy xác định tính đúng sai của các mệnh đề sau, "
    "biết rằng các điểm phụ được dựng như trên hình."
)


def _case_3(keys: list[bool | None] | None = None) -> GeneratedTrueFalse:
    keys = keys or [item[2] for item in _STATEMENTS_3]
    return GeneratedTrueFalse.model_validate(
        {
            **_base(3, SOURCE_3),
            "stem": _STEM_3,
            "statements": [
                {
                    "id": sid,
                    "content": content,
                    "isCorrect": key,
                    "modelIsCorrect": model,
                }
                for (sid, content, _, model), key in zip(
                    _STATEMENTS_3, keys, strict=True
                )
            ],
        }
    )


# --- solved points -------------------------------------------------------------------


def test_coordinate_figure_points_are_solved_exactly() -> None:
    points = figure_points(SOURCE_1)
    assert points is not None
    assert points["D"] == pytest.approx((8.0, 5.0))
    assert points["H"] == pytest.approx((121 / 26, 71 / 26))
    assert points["M"] == pytest.approx((4.5, 3.5))
    third = figure_points(SOURCE_3)
    assert third is not None
    assert third["N"] == pytest.approx((3.0, -8.0))
    assert third["K"] == pytest.approx((5.5, -1.5))
    assert figure_points(SOURCE_2)["D"] == pytest.approx((8.0, 5.0))  # type: ignore[index]


# --- single claims -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("claim", "expected"),
    [
        ("$\\overrightarrow{HD}=\\dfrac{1}{2}\\overrightarrow{BC}$", False),
        ("$\\overrightarrow{HD}\\perp\\overrightarrow{BC}$", False),
        ("$\\overrightarrow{AH}\\perp\\overrightarrow{BC}$", True),
        ("$\\overrightarrow{AD}=2\\overrightarrow{AM}$", True),
        ("Vectơ MA + vectơ MD = vectơ 0", True),
        ("Điểm D có tọa độ là (8;5).", True),
        ("D(8; 4)", False),
        ("$\\overrightarrow{BC}=(1;-5)$", True),
        ("vectơ AB . vectơ AC = 8", True),
        # Compound claims and points the figure does not fix are never judged.
        ("D(8;5) và H thuộc BC", None),
        ("Điểm E có tọa độ là (1;1).", None),
        ("Tam giác ABC vuông tại A.", None),
    ],
)
def test_judge_figure_claim(claim: str, expected: bool | None) -> None:
    assert judge_figure_claim(claim, figure_points(SOURCE_1)) is expected


def test_statement_c_is_false_on_the_figure() -> None:
    # 2·AM − 5/2·BC = (7;3) − (5/2;−25/2) = (9/2;31/2) ≠ AK = (9/2;−7/2):
    # the generator's solution slipped a sign, the key "false" is right.
    points = figure_points(SOURCE_3)
    assert judge_figure_claim(_STATEMENTS_3[2][1], points) is False
    assert judge_figure_claim(_STATEMENTS_3[1][1], points) is True


# --- the three cases of the job --------------------------------------------------------


def test_case_1_mcq_with_no_correct_choice_is_rejected() -> None:
    checked = check_figure_answer(_case_1(), SOURCE_1)
    assert checked.verification_status == VerificationStatus.NEEDS_REVIEW
    assert FIGURE_ANSWER_MISMATCH in checked.reject_reasons


def test_case_2_stem_referencing_hidden_relation_is_rejected() -> None:
    assert stem_references_hidden_data(_case_2().stem)
    checked = check_figure_answer(_case_2(), SOURCE_2)
    assert checked.verification_status == VerificationStatus.NEEDS_REVIEW
    assert STEM_REFERENCES_HIDDEN_DATA in checked.reject_reasons
    # The keyed length itself is right (HD = 5√442/26), so no answer mismatch.
    assert FIGURE_ANSWER_MISMATCH not in checked.reject_reasons


def test_stem_that_writes_its_relation_is_self_contained() -> None:
    stem = (
        "Cho D thỏa mãn hệ thức vectơ đã cho: vectơ AD = vectơ AB + vectơ AC. Tính HD."
    )
    assert not stem_references_hidden_data(stem)
    assert not stem_references_hidden_data("Quan sát hình vẽ bên, tính độ dài HD.")


def test_case_3_true_false_wrong_key_is_rejected() -> None:
    checked = check_figure_answer(_case_3(), SOURCE_3)
    assert checked.verification_status == VerificationStatus.NEEDS_REVIEW
    assert FIGURE_ANSWER_MISMATCH in checked.reject_reasons


def test_case_3_with_the_right_key_passes() -> None:
    checked = check_figure_answer(_case_3([True, True, False, False]), SOURCE_3)
    assert checked.verification_status == VerificationStatus.PASSED
    assert checked.reject_reasons == []


def test_mcq_with_the_right_key_passes() -> None:
    question = _case_1().model_copy(
        update={
            "choices": [
                *_case_1().choices[:3],
                _case_1()
                .choices[3]
                .model_copy(
                    update={"content": "$\\overrightarrow{AD}=2\\overrightarrow{AM}$"}
                ),
            ],
            "correct_labels": ["D"],
        }
    )
    checked = check_figure_answer(question, SOURCE_1)
    assert checked.verification_status == VerificationStatus.PASSED


def test_mcq_asking_for_the_false_claim_is_inverted() -> None:
    question = _case_1().model_copy(
        update={
            "stem": "Quan sát hình vẽ, mệnh đề nào sau đây sai?",
            "choices": [
                _case_1().choices[0],
                _case_1()
                .choices[0]
                .model_copy(
                    update={
                        "label": "B",
                        "content": "$\\overrightarrow{AD}=2\\overrightarrow{AM}$",
                    }
                ),
            ],
            "correct_labels": ["A"],
        }
    )
    assert (
        check_figure_answer(question, SOURCE_1).verification_status
        == VerificationStatus.PASSED
    )


# --- generator/verifier disagreement on a figure question ------------------------------


class _MockLLM:
    def __init__(self, response: BaseModel) -> None:
        self.response = response

    async def create_structured_completion(
        self,
        messages: list[dict[str, object]],
        response_model: type[BaseModel],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> BaseModel:
        del messages, response_model, model, temperature
        return self.response


def _true_false_slot():
    return build_blueprint(
        TeacherRequest.model_validate(
            {
                "subject": "Toán",
                "grade": 10,
                "topics": ["vectors"],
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


def _verdicts() -> TrueFalseIndependentSolveResult:
    return TrueFalseIndependentSolveResult(
        statements=[
            TrueFalseStatementVerdict(id="a", is_correct=True),
            TrueFalseStatementVerdict(id="b", is_correct=False),
        ]
    )


def _tf_draft(stem: str) -> TrueFalseDraftWithSolution:
    return TrueFalseDraftWithSolution(
        stem=stem,
        solution="N = A + 2 vectơ BC = (3;-8).",
        statements=[
            TrueFalseStatementDraftWithVerdict(
                id="a", content="Tam giác ABC có ba góc nhọn.", model_is_correct=True
            ),
            TrueFalseStatementDraftWithVerdict(
                id="b", content="Tam giác AMN có diện tích 19.", model_is_correct=True
            ),
        ],
    )


@pytest.mark.asyncio
async def test_figure_true_false_conflict_goes_to_review() -> None:
    result = await verify_true_false_cascade(
        _MockLLM(_verdicts()),
        _true_false_slot(),
        _tf_draft(with_figure_data(_STEM_3, SOURCE_3)),
        [],
        use_llm=True,
    )
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert LLM_VERIFIER_CONFLICT in result.reject_reasons


@pytest.mark.asyncio
async def test_text_true_false_conflict_still_goes_to_the_verifier() -> None:
    result = await verify_true_false_cascade(
        _MockLLM(_verdicts()),
        _true_false_slot(),
        _tf_draft("Cho tam giác ABC với A(1;2), B(4;6), C(5;1)."),
        [],
        use_llm=True,
    )
    assert result.verification_status == VerificationStatus.PASSED
    assert [item.is_correct for item in result.statements] == [True, False]
