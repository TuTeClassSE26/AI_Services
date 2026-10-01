"""Unit tests for assignment generation. No live OpenAI or Postgres calls."""

import pytest
from app.core.config import Settings
from app.schemas.assignment_generation import (
    Difficulty,
    DifficultyDistribution,
    GeneratedMcq,
    McqChoice,
    McqDraft,
    McqDraftWithSolution,
    QuestionDistribution,
    QuestionKind,
    TeacherRequest,
    TrueFalseDraft,
    TrueFalseStatementDraft,
    VerificationStatus,
)
from app.schemas.chunk import (
    ChunkPayload,
    SemanticCheckpoint,
    SolutionMethod,
)
from app.services.assignment_generation.blueprint import BlueprintError, build_blueprint
from app.services.assignment_generation.context_builder import (
    GenerationContext,
    select_generation_context,
)
from app.services.assignment_generation.generators import _messages
from app.services.assignment_generation.pipeline import AssignmentGenerationPipeline
from app.services.assignment_generation.verifiers import (
    check_essay_reference,
    verify_essay,
    verify_mcq,
    verify_true_false,
)
from app.services.essay_grading.retrieval_service import RetrievalResultItem
from app.services.essay_grading.rubric_generator import GeneratedRubricResult
from pydantic import ValidationError


def _request(**overrides: object) -> TeacherRequest:
    payload = {
        "subject": "Toán",
        "grade": 10,
        "chapter": "Phương trình",
        "topics": ["quadratic_equation"],
        "question_count": 10,
        "question_distribution": {"mcq": 4, "true_false": 3, "essay": 3},
        "difficulty_distribution": {"easy": 0.3, "medium": 0.5, "hard": 0.2},
        "total_score": 10,
    }
    payload.update(overrides)
    return TeacherRequest.model_validate(payload)


def _blueprint_slot():
    return build_blueprint(
        _request(
            question_count=1,
            question_distribution={"mcq": 1, "true_false": 0, "essay": 0},
            difficulty_distribution={"easy": 1, "medium": 0, "hard": 0},
            total_score=1,
        )
    )[0]


def _system_point_choices() -> list[McqChoice]:
    return [
        McqChoice(label="A", content="Hệ có nghiệm là $(2, 0)$."),
        McqChoice(label="B", content="Hệ có nghiệm là $(1, 1)$."),
        McqChoice(label="C", content="Hệ có nghiệm là $(0, 2)$."),
        McqChoice(label="D", content="Hệ có nghiệm là $(0, 0)$."),
    ]


def _half_plane_method(algebra: str, side: str) -> SolutionMethod:
    return SolutionMethod(
        method_id="M01",
        method_name="Miền nghiệm",
        checkpoints=[
            SemanticCheckpoint(step_order=1, name="Đổi dạng", expected_outcome=algebra),
            SemanticCheckpoint(step_order=2, name="Kết luận", expected_outcome=side),
        ],
    )


def _quadratic_choices() -> list[McqChoice]:
    return [
        McqChoice(label="A", content="x = 1, 6"),
        McqChoice(label="B", content="x = 2, 3"),
        McqChoice(label="C", content="x = -2, -3"),
        McqChoice(label="D", content="Vô nghiệm"),
    ]


def test_blueprint_allocates_counts_difficulty_and_score() -> None:
    slots = build_blueprint(_request())

    assert len(slots) == 10
    assert [slot.question_type for slot in slots].count(QuestionKind.MCQ) == 4
    assert [slot.question_type for slot in slots].count(QuestionKind.TRUE_FALSE) == 3
    assert [slot.question_type for slot in slots].count(QuestionKind.ESSAY) == 3
    assert [slot.difficulty for slot in slots].count(Difficulty.EASY) == 3
    assert [slot.difficulty for slot in slots].count(Difficulty.MEDIUM) == 5
    assert [slot.difficulty for slot in slots].count(Difficulty.HARD) == 2
    assert round(sum(slot.score for slot in slots), 2) == 10
    assert all(slot.requires_visual is False for slot in slots)


def test_blueprint_uses_largest_remainder_for_cents() -> None:
    slots = build_blueprint(
        _request(
            question_count=3,
            question_distribution={"mcq": 3, "true_false": 0, "essay": 0},
            difficulty_distribution={"easy": 1, "medium": 0, "hard": 0},
            total_score=10,
        )
    )

    assert [slot.score for slot in slots] == [3.34, 3.33, 3.33]
    assert round(sum(slot.score for slot in slots), 2) == 10


def test_blueprint_rejects_a_count_mismatch() -> None:
    request = TeacherRequest.model_construct(
        subject="Toán",
        grade=10,
        chapter=None,
        topics=["quadratic_equation"],
        question_count=10,
        question_distribution=QuestionDistribution(mcq=1, true_false=1, essay=1),
        difficulty_distribution=DifficultyDistribution(easy=0.3, medium=0.5, hard=0.2),
        total_score=10,
        lesson_context=None,
    )

    with pytest.raises(BlueprintError):
        build_blueprint(request)


def test_difficulty_distribution_must_sum_to_one() -> None:
    with pytest.raises(ValidationError):
        DifficultyDistribution(easy=0.5, medium=0.5, hard=0.5)


def test_context_keeps_methods_and_omits_sample_problem() -> None:
    context = select_generation_context(
        [
            _item("c1", "M01", "Delta", "SECRET PROBLEM ONE", ["sai dấu"]),
            _item("c2", "M02", "Phân tích nhân tử", "SECRET PROBLEM TWO", []),
        ]
    )

    assert "Delta" in context.prompt_text
    assert "Phân tích nhân tử" in context.prompt_text
    assert "sai dấu" in context.prompt_text
    assert "SECRET PROBLEM" not in context.prompt_text
    assert "OUTCOME 2x + 3y > 6" not in context.prompt_text
    assert context.source_problems == ["SECRET PROBLEM ONE", "SECRET PROBLEM TWO"]
    assert context.chunk_ids == ["c1", "c2"]


def test_mcq_verifier_selects_the_solved_choice() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraft(
            stem="Nghiệm của phương trình x^2 - 5x + 6 = 0 là:",
            choices=_quadratic_choices(),
        ),
        [],
    )

    assert result.verification_status == VerificationStatus.PASSED
    assert result.correct_labels == ["B"]


def test_mcq_verifier_rejects_equivalent_choices() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraft(
            stem="Nghiệm của phương trình x^2 - 5x + 6 = 0 là:",
            choices=[
                McqChoice(label="A", content="x = 2, 3"),
                McqChoice(label="B", content="x = 3, 2"),
                McqChoice(label="C", content="x = 1"),
                McqChoice(label="D", content="x = 0"),
            ],
        ),
        [],
    )

    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert result.correct_labels == []
    assert "equivalent choices" in result.reject_reasons


def test_mcq_verifier_rejects_when_no_choice_matches() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraft(
            stem="Nghiệm của phương trình x^2 - 5x + 6 = 0 là:",
            choices=[
                McqChoice(label="A", content="x = 1, 6"),
                McqChoice(label="B", content="x = -2, -3"),
                McqChoice(label="C", content="x = 0"),
                McqChoice(label="D", content="Vô nghiệm"),
            ],
        ),
        [],
    )

    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "no unique choice matches the solved roots" in result.reject_reasons


def test_point_inequality_with_no_satisfying_choice() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraft(
            stem="Chọn nghiệm của $3x + 5y < 20$?",
            choices=[
                McqChoice(label="A", content="$(2, 3)$"),
                McqChoice(label="B", content="$(1, 5)$"),
                McqChoice(label="C", content="$(0, 4)$"),
                McqChoice(label="D", content="$(5, 1)$"),
            ],
        ),
        [],
    )

    assert result.correct_labels == []
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "no unique choice satisfies the inequalities" in result.reject_reasons


def test_system_inequality_selects_the_checked_point() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraftWithSolution(
            stem=r"Chọn nghiệm của hệ \(\begin{cases} 2x + 3y < 6 \\ x - y \geq 1 \end{cases}\)?",
            choices=_system_point_choices(),
            solution="Thử từng điểm.",
            model_answer="A",
        ),
        [],
    )

    assert result.verification_status == VerificationStatus.PASSED
    assert result.correct_labels == ["A"]
    assert result.model_answer == "A"


def test_system_inequality_keeps_key_when_model_disagrees() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraftWithSolution(
            stem=r"Chọn nghiệm của hệ \(\begin{cases} 2x + 3y < 6 \\ x - y \geq 1 \end{cases}\)?",
            choices=_system_point_choices(),
            solution="Thử từng điểm.",
            model_answer="B",
        ),
        [],
    )

    assert result.correct_labels == ["A"]
    assert result.model_answer == "B"
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "model answer disagrees with checked key" in result.reject_reasons


def test_half_plane_side_must_match_the_inequality() -> None:
    conflict = check_essay_reference(
        _half_plane_method("$y \\leq \\frac{3}{4}x - 3$", "nửa mặt phẳng bên trên"),
        "Miền nghiệm là nửa mặt phẳng bên trên.",
    )
    agree = check_essay_reference(
        _half_plane_method("$y \\leq \\frac{3}{4}x - 3$", "nửa mặt phẳng bên dưới"),
        "Miền nghiệm là nửa mặt phẳng bên dưới.",
    )

    assert conflict[0] == VerificationStatus.NEEDS_REVIEW
    assert "half-plane side contradicts the inequality" in conflict[1]
    assert agree == (VerificationStatus.PASSED, [])


def test_equivalent_inequality_forms_have_no_key() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraftWithSolution(
            stem="Tìm miền nghiệm của $3x + 5y < 15$?",
            choices=[
                McqChoice(label="A", content=r"$y < 3 - \frac{3}{5}x$"),
                McqChoice(label="B", content=r"$y < \frac{15 - 3x}{5}$"),
                McqChoice(label="C", content=r"$y > \frac{15 - 3x}{5}$"),
                McqChoice(label="D", content=r"$y > 3 - \frac{3}{5}x$"),
            ],
            solution="Rút y.",
            model_answer="B",
        ),
        [],
    )

    assert result.correct_labels == []
    assert result.model_answer == "B"
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "equivalent choices" in result.reject_reasons


def test_unique_rearranged_inequality_fills_the_checked_label() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraftWithSolution(
            stem="Tìm miền nghiệm của $3x + 5y < 15$?",
            choices=[
                McqChoice(label="A", content=r"$y < \frac{15 - 3x}{5}$"),
                McqChoice(label="B", content=r"$y > \frac{15 - 3x}{5}$"),
                McqChoice(label="C", content=r"$y < 15 - 3x$"),
                McqChoice(label="D", content=r"$y \le \frac{15 - 3x}{5}$"),
            ],
            solution="Rút y.",
            model_answer="A",
        ),
        [],
    )

    assert result.verification_status == VerificationStatus.PASSED
    assert result.correct_labels == ["A"]


def _power_system_stem() -> str:
    return (
        r"Giải hệ $2^{2}x+3y-5\le 0$ và $-4x+6y+2>0$. "
        r"Hãy chọn tập các cặp $(x,y)$ thỏa mãn cả hai bất phương trình."
    )


def _power_system_choices() -> list[McqChoice]:
    return [
        McqChoice(
            label="A",
            content=(
                r"Tập các $(x,y)$ sao cho $y\le \dfrac{5-4x}{3}$ "
                r"và $y>\dfrac{4x-2}{6}$."
            ),
        ),
        McqChoice(
            label="B",
            content=(
                r"Tập các $(x,y)$ sao cho $y\le \dfrac{5-4x}{3}$ "
                r"và $y>\dfrac{2-4x}{6}$."
            ),
        ),
        McqChoice(
            label="C",
            content=(
                r"Tập các $(x,y)$ sao cho $y\le \dfrac{5-4x}{3}$ "
                r"và $y>\dfrac{4x+2}{6}$."
            ),
        ),
        McqChoice(
            label="D",
            content=(
                r"Tập các $(x,y)$ sao cho $y< \dfrac{5-4x}{3}$ "
                r"và $y\ge \dfrac{4x-2}{6}$."
            ),
        ),
    ]


def test_constant_power_system_selects_the_checked_bundle() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraftWithSolution(
            stem=_power_system_stem(),
            choices=_power_system_choices(),
            solution="Rút y.",
            model_answer="A",
        ),
        [],
    )

    assert result.verification_status == VerificationStatus.PASSED
    assert result.correct_labels == ["A"]
    assert result.model_answer == "A"


def test_equivalent_system_bundles_have_no_key() -> None:
    choices = _power_system_choices()
    choices[1] = McqChoice(
        label="B",
        content=(
            r"Tập các $(x,y)$ sao cho $y>\dfrac{4x-2}{6}$ "
            r"và $y\le \dfrac{5-4x}{3}$."
        ),
    )
    result = verify_mcq(
        _blueprint_slot(),
        McqDraft(
            stem=_power_system_stem(),
            choices=choices,
        ),
        [],
    )

    assert result.correct_labels == []
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "equivalent choices" in result.reject_reasons


def test_system_bundle_keeps_key_when_model_disagrees() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraftWithSolution(
            stem=_power_system_stem(),
            choices=_power_system_choices(),
            solution="Rút y.",
            model_answer="B",
        ),
        [],
    )

    assert result.correct_labels == ["A"]
    assert result.model_answer == "B"
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "model answer disagrees with checked key" in result.reject_reasons


def test_quadratic_term_stays_without_a_checker() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraftWithSolution(
            stem=(
                r"Cho hệ (1) $2x-3y+1\le 0$; (2) $-x+y^2-2<0$. "
                r"Hãy xác định xem đây có phải là một hệ bất phương trình bậc nhất hai ẩn không?"
            ),
            choices=[
                McqChoice(label="A", content="Có, vì mỗi biểu thức chỉ chứa các biến bậc nhất."),
                McqChoice(label="B", content=r"Không, vì bất phương trình (2) chứa hạng tử $y^2$ là bậc hai."),
                McqChoice(label="C", content="Có, vì chỉ cần bất phương trình (1) là bậc nhất là đủ."),
                McqChoice(label="D", content="Không, vì bất phương trình (1) có số hằng số nên không phải bậc nhất."),
            ],
            solution="Hạng tử bậc hai.",
            model_answer="B",
        ),
        [],
    )

    assert result.correct_labels == []
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "no compatible checker" in result.reject_reasons


def test_writer_prompt_keeps_the_region_task() -> None:
    context = GenerationContext(prompt_text=r"Common error: Nhầm $2^2x$ với $x^2$.")
    essay = _blueprint_slot().model_copy(update={"question_type": QuestionKind.ESSAY})
    user = _messages("system", essay, context)[1]["content"]
    assert isinstance(user, str)

    assert "Lỗi thường gặp chỉ dùng để tạo lựa chọn sai" in user
    assert "Đề vẫn yêu cầu giải hoặc mô tả miền nghiệm" in user
    assert "Không yêu cầu vẽ hình hay giao diện" in user
    assert r"Nhầm $2^2x$" in user


def test_half_plane_description_keeps_the_checked_side() -> None:
    result = verify_mcq(
        _blueprint_slot(),
        McqDraftWithSolution(
            stem=r"Chọn miền nghiệm của hệ $2x + 3y > 6$ và $4x - y \le 5$?",
            choices=[
                McqChoice(
                    label="A",
                    content=(
                        r"Miền nằm trên đường thẳng \( 2x + 3y = 6 \) "
                        r"và dưới đường thẳng \( 4x - y = 5 \)"
                    ),
                ),
                McqChoice(
                    label="B",
                    content=(
                        r"Miền nằm dưới đường thẳng \( 2x + 3y = 6 \) "
                        r"và trên đường thẳng \( 4x - y = 5 \)"
                    ),
                ),
                McqChoice(
                    label="C",
                    content=(
                        r"Miền nằm trên cả hai đường thẳng \( 2x + 3y = 6 \) "
                        r"và \( 4x - y = 5 \)"
                    ),
                ),
                McqChoice(
                    label="D",
                    content=(
                        r"Miền nằm dưới cả hai đường thẳng \( 2x + 3y = 6 \) "
                        r"và \( 4x - y = 5 \)"
                    ),
                ),
            ],
            solution="Xét từng đường.",
            model_answer="A",
        ),
        [],
    )

    assert result.correct_labels == ["C"]
    assert result.model_answer == "A"
    assert result.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "model answer disagrees with checked key" in result.reject_reasons


def test_below_a_lower_bound_needs_review() -> None:
    method = SolutionMethod(
        method_id="M01",
        method_name="Miền nghiệm",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Đường 1",
                expected_outcome=r"$y > \frac{6 - 2x}{3}$",
            ),
            SemanticCheckpoint(
                step_order=2,
                name="Đường 2",
                expected_outcome=r"$y \ge x - 4$",
            ),
            SemanticCheckpoint(
                step_order=3,
                name="Phía",
                expected_outcome=(
                    "Vẽ đường thẳng $y = x - 4$ "
                    "và chọn nửa mặt phẳng dưới đường thẳng."
                ),
            ),
        ],
    )

    status, reasons = check_essay_reference(method, "Miền nghiệm là giao của hai miền.")

    assert status == VerificationStatus.NEEDS_REVIEW
    assert "half-plane side contradicts the inequality" in reasons


def test_weak_inequality_cannot_drop_its_boundary() -> None:
    status, reasons = check_essay_reference(
        _half_plane_method(r"$x - y \le 4$", "Biểu diễn đường biên."),
        r"Không lấy đường biên $x - y = 4$.",
    )

    assert status == VerificationStatus.NEEDS_REVIEW
    assert "boundary inclusion contradicts the inequality" in reasons


def test_strict_line_may_exclude_its_own_boundary() -> None:
    method = SolutionMethod(
        method_id="M01",
        method_name="Miền nghiệm",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Đường 1",
                expected_outcome=(
                    r"$2x + 3y > 6$. Không lấy biên $2x + 3y = 6$."
                ),
            ),
            SemanticCheckpoint(
                step_order=2,
                name="Đường 2",
                expected_outcome=r"$x - y \le 4$.",
            ),
        ],
    )

    status, reasons = check_essay_reference(method, "Giao của hai nửa mặt phẳng.")

    assert (status, reasons) == (VerificationStatus.PASSED, [])


def test_true_false_verifier_checks_viete() -> None:
    result = verify_true_false(
        _blueprint_slot().model_copy(update={"question_type": QuestionKind.TRUE_FALSE}),
        TrueFalseDraft(
            stem="Cho phương trình x^2 - 5x + 6 = 0.",
            statements=[
                TrueFalseStatementDraft(id="a", content="Tổng hai nghiệm bằng 5."),
                TrueFalseStatementDraft(id="b", content="Tích hai nghiệm bằng -6."),
                TrueFalseStatementDraft(id="c", content="Tích hai nghiệm bằng 6."),
            ],
        ),
        [],
    )

    assert result.verification_status == VerificationStatus.PASSED
    assert [statement.is_correct for statement in result.statements] == [True, False, True]


def test_essay_reference_keeps_checkpoints() -> None:
    method = SolutionMethod(
        method_id="M01",
        method_name="Phân tích nhân tử",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Phân tích",
                expected_outcome="(x-2)(x-3)=0",
                relative_weight=1.0,
            )
        ],
    )

    status, reasons = check_essay_reference(method, "x=2 hoặc x=3")

    assert status == VerificationStatus.PASSED
    assert reasons == []
    assert method.checkpoints[0].expected_outcome


def test_essay_reference_without_checkpoints_needs_review() -> None:
    status, reasons = check_essay_reference(
        SolutionMethod(method_id="M01", method_name="Thiếu bước", checkpoints=[]),
        "",
    )

    assert status == VerificationStatus.NEEDS_REVIEW
    assert "missing checkpoints" in reasons
    assert "missing final answer" in reasons


@pytest.mark.asyncio
async def test_pipeline_regenerates_a_failed_question_once() -> None:
    llm = _FailingLLM()
    settings = Settings(
        _env_file=None,
        assignment_generation_max_retries_per_question=1,
        assignment_generation_concurrency=1,
    )
    pipeline = AssignmentGenerationPipeline(
        settings=settings,
        retrieval=_EmptyRetrieval(),
        llm=llm,
        rubric_generator=_UnusedRubric(),  # type: ignore[arg-type]
    )

    result = await pipeline.run(
        _request(
            question_count=1,
            question_distribution={"mcq": 1, "true_false": 0, "essay": 0},
            difficulty_distribution={"easy": 1, "medium": 0, "hard": 0},
            total_score=1,
        )
    )

    assert llm.calls == 2
    assert result.questions[0].verification_status == VerificationStatus.NEEDS_REVIEW


@pytest.mark.asyncio
async def test_classification_item_is_not_retried() -> None:
    llm = _ScriptedLLM(
        [
            _solved_draft(
                "Chọn mô tả đúng của phương trình bậc hai?",
                ["Có bậc hai", "Có bậc ba", "Vô nghiệm", "Không có ẩn"],
                model_answer="A",
                solution="Bậc của x là 2.",
            )
        ]
    )
    result = await _run_mcq(llm, retries=2, include_solution=True)
    question = result.questions[0]
    assert isinstance(question, GeneratedMcq)

    assert llm.calls == 1
    assert question.verification_status == VerificationStatus.NEEDS_REVIEW
    assert "no compatible checker" in question.reject_reasons
    assert question.correct_labels == []
    assert question.model_answer == "A"
    assert question.solution == "Bậc của x là 2."


@pytest.mark.asyncio
async def test_pipeline_keeps_the_cleaner_attempt() -> None:
    llm = _ScriptedLLM(
        [
            _solved_draft(
                "Giải phương trình x^2 - 5x + 6 = 0.",
                ["x = 1", "x = 0", "x = 4", "x = 7"],
            ),
            _solved_draft("Xét các biểu thức sau đây.", ["1", "2", "3", "4"]),
        ]
    )
    result = await _run_mcq(llm, retries=1, include_solution=False)
    question = result.questions[0]

    assert llm.calls == 2
    assert isinstance(question, GeneratedMcq)
    assert question.stem.startswith("Giải phương trình")
    assert "no unique choice matches the solved roots" in question.reject_reasons


@pytest.mark.asyncio
async def test_fake_relation_is_retried() -> None:
    llm = _ScriptedLLM(
        [
            _solved_draft(
                "Chọn bất phương trình đúng?",
                ["$x + 1 \\rightarrow 2$", "Ba", "Bốn", "Năm"],
                model_answer="A",
                solution="Dấu nối không phải quan hệ.",
            ),
            _solved_draft(
                "Chọn mô tả đúng?",
                ["Bậc nhất", "Bậc hai", "Bậc ba", "Bậc bốn"],
                model_answer="A",
                solution="Ẩn có bậc nhất.",
            ),
        ]
    )
    result = await _run_mcq(llm, retries=1, include_solution=True)
    question = result.questions[0]
    assert isinstance(question, GeneratedMcq)

    assert llm.calls == 2
    assert question.stem == "Chọn mô tả đúng?"
    assert question.correct_labels == []
    assert "formula uses a non-relation between expressions" not in question.reject_reasons


@pytest.mark.asyncio
async def test_include_solution_off_omits_model_answer_fields() -> None:
    llm = _ScriptedLLM(
        [
            McqDraft(
                stem="Chọn mô tả đúng?",
                choices=[
                    McqChoice(label="A", content="Bậc nhất"),
                    McqChoice(label="B", content="Bậc hai"),
                    McqChoice(label="C", content="Bậc ba"),
                    McqChoice(label="D", content="Bậc bốn"),
                ],
            )
        ]
    )
    await _run_mcq(llm, retries=0, include_solution=False)

    assert llm.calls == 1
    assert llm.response_models == [McqDraft]
    assert "model_answer" not in llm.system_prompts[0]


@pytest.mark.asyncio
async def test_pipeline_prefers_attempt_with_checked_key() -> None:
    llm = _ScriptedLLM(
        [
            _solved_draft(
                "Chọn nghiệm của $3x + 5y < 20$?",
                ["$(2, 3)$", "$(1, 5)$", "$(0, 4)$", "$(5, 1)$"],
                model_answer="A",
                solution="Không điểm nào thỏa.",
            ),
            _solved_draft(
                r"Chọn nghiệm của hệ \(\begin{cases} 2x + 3y < 6 \\ x - y \geq 1 \end{cases}\)?",
                [
                    "Hệ có nghiệm là $(2, 0)$.",
                    "Hệ có nghiệm là $(1, 1)$.",
                    "Hệ có nghiệm là $(0, 2)$.",
                    "Hệ có nghiệm là $(0, 0)$.",
                ],
                model_answer="B",
                solution="Thử từng điểm.",
            ),
        ]
    )
    result = await _run_mcq(llm, retries=1, include_solution=True)
    question = result.questions[0]
    assert isinstance(question, GeneratedMcq)

    assert llm.calls == 2
    assert question.correct_labels == ["A"]
    assert question.model_answer == "B"
    assert "model answer disagrees with checked key" in question.reject_reasons


@pytest.mark.asyncio
async def test_second_question_does_not_reuse_chunk_ids() -> None:
    retrieval = _ChunkRetrieval(
        [
            _item("c1", "M01", "Delta", "Đề mẫu một", ["sai dấu"]),
            _item("c2", "M02", "Phân tích", "Đề mẫu hai", []),
            _item("c3", "M03", "Đặt ẩn", "Đề mẫu ba", []),
        ]
    )
    llm = _ScriptedLLM(
        [
            _solved_draft("Chọn mô tả đúng của câu một?", ["Một", "Hai", "Ba", "Bốn"]),
            _solved_draft("Chọn mô tả đúng của câu hai?", ["Năm", "Sáu", "Bảy", "Tám"]),
        ]
    )
    pipeline = AssignmentGenerationPipeline(
        settings=Settings(
            _env_file=None,
            assignment_generation_max_retries_per_question=0,
            assignment_generation_concurrency=1,
            assignment_generation_include_solution=False,
        ),
        retrieval=retrieval,
        llm=llm,
        rubric_generator=_UnusedRubric(),  # type: ignore[arg-type]
    )
    result = await pipeline.run(
        _request(
            question_count=2,
            question_distribution={"mcq": 2, "true_false": 0, "essay": 0},
            difficulty_distribution={"easy": 1, "medium": 0, "hard": 0},
            total_score=2,
        )
    )

    assert result.questions[0].retrieved_chunk_ids == ["c1", "c2"]
    assert "c1" not in result.questions[1].retrieved_chunk_ids
    assert "c2" not in result.questions[1].retrieved_chunk_ids
    assert result.questions[1].retrieved_chunk_ids == ["c3"]


def test_generated_essay_exposes_solution_checkpoints() -> None:
    method = SolutionMethod(
        method_id="M01",
        method_name="Phân tích nhân tử",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Phân tích",
                expected_outcome="(x-2)(x-3)=0",
                relative_weight=1.0,
            )
        ],
    )
    rubric = GeneratedRubricResult(
        question_id="q1",
        raw_problem="Giải phương trình.",
        solution_method=method,
        final_answer="x=2 hoặc x=3",
    )
    generated = verify_essay(_blueprint_slot(), "Giải phương trình x^2 - 5x + 6 = 0.", rubric, ["c1"])

    assert generated.solution_method.checkpoints
    assert generated.verification_status == VerificationStatus.PASSED


class _FailingLLM:
    def __init__(self) -> None:
        self.calls = 0

    async def create_structured_completion(
        self,
        messages: list[dict[str, object]],
        response_model: type[McqDraft],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> McqDraft:
        del messages, model, temperature
        self.calls += 1
        assert response_model is McqDraftWithSolution
        return McqDraftWithSolution(
            stem="Tính giá trị của biểu thức sau.",
            choices=[
                McqChoice(label="A", content="1"),
                McqChoice(label="B", content="2"),
                McqChoice(label="C", content="3"),
                McqChoice(label="D", content="4"),
            ],
            solution="Chưa đủ dữ kiện.",
            model_answer="A",
        )


class _ScriptedLLM:
    def __init__(self, drafts: list[McqDraft]) -> None:
        self._drafts = drafts
        self.calls = 0
        self.response_models: list[type[McqDraft]] = []
        self.system_prompts: list[str] = []

    async def create_structured_completion(
        self,
        messages: list[dict[str, object]],
        response_model: type[McqDraft],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> McqDraft:
        del model, temperature
        self.calls += 1
        self.response_models.append(response_model)
        system = messages[0]["content"]
        assert isinstance(system, str)
        self.system_prompts.append(system)
        draft = self._drafts[min(self.calls, len(self._drafts)) - 1]
        assert isinstance(draft, response_model)
        return draft


class _ChunkRetrieval:
    def __init__(self, items: list[RetrievalResultItem]) -> None:
        self._items = items

    async def retrieve_reference_rubrics(self, **kwargs: object) -> list[RetrievalResultItem]:
        del kwargs
        return list(self._items)


def _solved_draft(
    stem: str,
    contents: list[str],
    *,
    model_answer: str | None = None,
    solution: str | None = None,
) -> McqDraft:
    choices = [
        McqChoice(label=label, content=content)
        for label, content in zip("ABCD", contents, strict=True)
    ]
    if model_answer is None:
        return McqDraft(stem=stem, choices=choices)
    return McqDraftWithSolution(
        stem=stem,
        choices=choices,
        solution=solution or "Lời giải ngắn.",
        model_answer=model_answer,
    )


async def _run_mcq(llm: object, *, retries: int, include_solution: bool):
    pipeline = AssignmentGenerationPipeline(
        settings=Settings(
            _env_file=None,
            assignment_generation_max_retries_per_question=retries,
            assignment_generation_concurrency=1,
            assignment_generation_include_solution=include_solution,
        ),
        retrieval=_EmptyRetrieval(),
        llm=llm,  # type: ignore[arg-type]
        rubric_generator=_UnusedRubric(),  # type: ignore[arg-type]
    )
    return await pipeline.run(
        _request(
            question_count=1,
            question_distribution={"mcq": 1, "true_false": 0, "essay": 0},
            difficulty_distribution={"easy": 1, "medium": 0, "hard": 0},
            total_score=1,
        )
    )


class _EmptyRetrieval:
    async def retrieve_reference_rubrics(self, **kwargs: object) -> list[RetrievalResultItem]:
        del kwargs
        return []


class _UnusedRubric:
    async def generate_rubric_for_question(self, **kwargs: object) -> GeneratedRubricResult:
        del kwargs
        raise AssertionError("essay rubric should not run for an MCQ slot")


def _item(
    chunk_id: str,
    method_id: str,
    method_name: str,
    raw_problem: str,
    pitfalls: list[str],
) -> RetrievalResultItem:
    return RetrievalResultItem(
        chunk_id=chunk_id,
        doc_id="doc-1",
        chunk_type="CHILD_METHOD",
        final_score=0.9,
        vector_score=0.8,
        lexical_score=0.7,
        metadata_score=0.6,
        raw_content=method_name,
        payload=ChunkPayload(
            doc_id="doc-1",
            chunk_type="CHILD_METHOD",
            subject="Toán",
            grade=10,
            topic="quadratic_equation",
            method_id=method_id,
            method_name=method_name,
            core_concept=method_name,
            final_answer="x=2 hoặc x=3",
            raw_problem=raw_problem,
            common_pitfalls=pitfalls,
            checkpoints=[
                SemanticCheckpoint(
                    step_order=1,
                    name="Đối chiếu",
                    expected_outcome="OUTCOME 2x + 3y > 6",
                )
            ],
        ),
    )
