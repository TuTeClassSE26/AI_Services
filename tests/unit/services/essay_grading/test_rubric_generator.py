"""Unit tests for RubricGeneratorService RAG similarity threshold bypass logic."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from app.schemas.chunk import ChunkPayload, SemanticCheckpoint
from app.services.essay_grading.retrieval_service import RetrievalResultItem
from app.services.essay_grading.rubric_generator import (
    LLMRubricCheckpointDraft,
    LLMRubricDraftOutput,
    LLMRubricSynthesisOutput,
    RubricGeneratorService,
    validate_generated_rubric_math,
)


@pytest.fixture
def mock_retrieval_service():
    service = MagicMock()
    service.retrieve_reference_rubrics = AsyncMock()
    return service


@pytest.fixture
def mock_llm_client():
    client = MagicMock()
    client.create_structured_completion = AsyncMock()
    return client


@pytest.fixture
def sample_match_item():
    payload = ChunkPayload(
        doc_id="doc_101",
        chunk_type="PARENT_DOC",
        subject="Toán",
        grade=10,
        topic="Phương trình",
        raw_problem="Giải phương trình 2x + 4 = 0",
        core_concept="Phương trình bậc nhất một ẩn",
        final_answer="x = -2",
        method_id="M01",
        method_name="Phương pháp đại số SGK",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1, name="Chuyển vế", expected_outcome="2x = -4"
            ),
            SemanticCheckpoint(
                step_order=2, name="Chia 2 vế", expected_outcome="x = -2"
            ),
        ],
    )
    return RetrievalResultItem(
        chunk_id="chunk_101",
        doc_id="doc_101",
        chunk_type="PARENT_DOC",
        final_score=0.96,  # Near-exact similarity score 0.96 >= 0.95 threshold
        vector_score=0.96,
        lexical_score=0.95,
        metadata_score=1.0,
        payload=payload,
        raw_content="Giải phương trình 2x + 4 = 0",
    )


@pytest.mark.asyncio
async def test_rubric_generator_bypasses_llm_when_similarity_above_threshold(
    mock_retrieval_service,
    mock_llm_client,
    sample_match_item,
):
    """When RAG score (0.96) >= threshold (0.95), LLM call is bypassed and seeded rubric is returned with methods populated."""
    mock_retrieval_service.retrieve_reference_rubrics.return_value = [sample_match_item]

    service = RubricGeneratorService(
        retrieval_service=mock_retrieval_service,
        llm_client=mock_llm_client,
    )

    result = await service.generate_rubric_for_question(
        raw_problem="Giải phương trình 2x + 4 = 0",
        question_id="q_test_01",
        subject="Toán",
        grade=10,
    )

    assert result.question_id == "q_test_01"
    assert result.matched_chunk_id == "chunk_101"
    assert result.similarity_score == 0.96
    assert result.core_concept == "Phương trình bậc nhất một ẩn"
    assert result.final_answer == "x = -2"
    assert len(result.solution_method.checkpoints) == 2
    assert len(result.methods) == 1
    assert result.methods[0].checkpoints == result.solution_method.checkpoints
    mock_llm_client.create_structured_completion.assert_not_awaited()


@pytest.mark.asyncio
async def test_rubric_generator_calls_llm_when_similarity_below_threshold(
    mock_retrieval_service,
    mock_llm_client,
    sample_match_item,
):
    """When RAG score (0.82) < threshold (0.95), LLM synthesis is invoked."""
    sample_match_item.final_score = 0.82
    mock_retrieval_service.retrieve_reference_rubrics.return_value = [sample_match_item]
    mock_llm_client.create_structured_completion.return_value = LLMRubricDraftOutput(
        core_concept="Phương trình bậc nhất",
        final_answer="$x = -2$",
        method_name="Biến đổi đại số",
        checkpoints=[
            LLMRubricCheckpointDraft(
                step_order=1,
                name="Giải phương trình",
                expected_outcome="$2x = -4 \\Leftrightarrow x = -2$",
                weight_units=1,
            ),
        ],
        common_pitfalls=["Nhầm dấu khi chuyển vế"],
    )

    service = RubricGeneratorService(
        retrieval_service=mock_retrieval_service,
        llm_client=mock_llm_client,
    )

    result = await service.generate_rubric_for_question(
        raw_problem="Giải phương trình 2x + 4 = 0",
        question_id="q_test_02",
        subject="Toán",
        grade=10,
    )

    assert result.question_id == "q_test_02"
    assert result.similarity_score == 0.82
    assert result.matched_chunk_id == "chunk_101"
    assert len(result.methods) == 1
    mock_llm_client.create_structured_completion.assert_awaited_once()


@pytest.mark.asyncio
async def test_low_similarity_chunk_is_not_sent_to_the_rubric_prompt(
    mock_retrieval_service,
    mock_llm_client,
    sample_match_item,
):
    sample_match_item.final_score = 0.41
    sample_match_item.payload.core_concept = "Miền nghiệm hệ bất phương trình"
    mock_retrieval_service.retrieve_reference_rubrics.return_value = [sample_match_item]
    mock_llm_client.create_structured_completion.return_value = (
        LLMRubricSynthesisOutput(
            core_concept="Định lí sin",
            final_answer="AC",
            strategy_steps=["Tính góc"],
            method_name="Giải tam giác",
            checkpoints=[
                SemanticCheckpoint(step_order=1, name="Góc", expected_outcome="49 độ")
            ],
        )
    )
    service = RubricGeneratorService(mock_retrieval_service, mock_llm_client)
    result = await service.generate_rubric_for_question(
        raw_problem="Tính độ rộng con sông.",
        question_id="q_low",
        subject="Toán",
        grade=10,
    )
    messages = mock_llm_client.create_structured_completion.call_args.kwargs["messages"]
    prompt = messages[1]["content"]
    assert "ĐỘ TƯƠNG ĐỒNG THẤP" not in prompt
    assert "Miền nghiệm" not in prompt
    assert result.matched_chunk_id is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "field", ["raw_solution", "current_rubric", "teacher_feedback"]
)
async def test_teacher_input_disables_high_similarity_bypass_and_reaches_prompt(
    mock_retrieval_service, mock_llm_client, sample_match_item, field
):
    mock_retrieval_service.retrieve_reference_rubrics.return_value = [sample_match_item]
    mock_llm_client.create_structured_completion.return_value = (
        LLMRubricSynthesisOutput(
            core_concept="Equation",
            final_answer="x = -2",
            strategy_steps=[],
            method_name="Teacher method",
            common_pitfalls=[],
            checkpoints=[
                SemanticCheckpoint(
                    step_order=1, name="Solve", expected_outcome="x = -2"
                )
            ],
        )
    )
    marker = "TEACHER_REFERENCE_MARKER"
    value = {"finalAnswer": marker} if field == "current_rubric" else marker
    service = RubricGeneratorService(mock_retrieval_service, mock_llm_client)
    await service.generate_rubric_for_question(
        raw_problem="2x + 4 = 0", **{field: value}
    )
    mock_llm_client.create_structured_completion.assert_awaited_once()
    messages = mock_llm_client.create_structured_completion.call_args.kwargs["messages"]
    assert marker in messages[1]["content"]
    assert "ưu tiên dùng lời giải đó" in messages[0]["content"]


def test_sanitize_latex_text_repairs_json_control_chars_and_missing_backslashes():
    from app.services.essay_grading.rubric_generator import sanitize_latex_text

    # Case 1: \r (0x0D) followed by ightarrow -> \rightarrow, \f (0x0C) followed by rac -> \frac
    corrupted_vector = "\rightarrow{OA} = \frac{-1}{2} \rightarrow{AC}"  # \r and \f in standard string are control chars
    repaired = sanitize_latex_text(corrupted_vector)
    assert "\\rightarrow{OA}" in repaired
    assert "\\frac{-1}{2}" in repaired

    # Case 2: ightarrow without backslash -> \overrightarrow
    missing_bs = "ightarrow{AB} + ightarrow{BC} = ightarrow{AC}"
    repaired_bs = sanitize_latex_text(missing_bs)
    assert "\\overrightarrow{AB}" in repaired_bs
    assert "\\overrightarrow{AC}" in repaired_bs

    # Case 3: rac{-1}{2} without backslash -> \frac{-1}{2}
    missing_frac = "k = rac{-1}{2}"
    repaired_frac = sanitize_latex_text(missing_frac)
    assert "k = \\frac{-1}{2}" in repaired_frac

    # The completed assignment event must not carry text PostgreSQL cannot store.
    corrupted_control_text = "Giải b\x00ài to\x01án\x11 tuyến tính"
    assert sanitize_latex_text(corrupted_control_text) == "Giải bài toán tuyến tính"


def test_validate_generated_rubric_math_flags_wrong_vector_norm_radicand():
    result = LLMRubricSynthesisOutput(
        core_concept="Tính độ dài vectơ",
        final_answer=r"$\left|2\overrightarrow{AB}-\overrightarrow{AC}\right|=3\sqrt{2}$",
        strategy_steps=[],
        method_name="Tọa độ",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Tính độ dài",
                expected_outcome=(
                    r"$\left|2 \overrightarrow{AB} - \overrightarrow{AC}\right| = "
                    r"\sqrt{(3\sqrt{2})^2 + (-3\sqrt{2})^2} = \sqrt{18} = 3\sqrt{2}$."
                ),
            )
        ],
        common_pitfalls=[],
    )

    issues = validate_generated_rubric_math(result)

    assert issues
    assert r"\sqrt{36}" in issues[0]


@pytest.mark.asyncio
async def test_rubric_generator_self_corrects_failed_math_validation(
    mock_retrieval_service,
    mock_llm_client,
):
    """A generated rubric with a deterministic arithmetic contradiction gets one correction pass."""
    mock_retrieval_service.retrieve_reference_rubrics.return_value = []
    bad_result = LLMRubricSynthesisOutput(
        core_concept="Tính độ dài vectơ",
        final_answer=r"$\left|2\overrightarrow{AB}-\overrightarrow{AC}\right|=3\sqrt{2}$",
        strategy_steps=["Đặt tọa độ", "Tính độ dài"],
        method_name="Tọa độ",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Tính độ dài",
                expected_outcome=(
                    r"$\left|2 \overrightarrow{AB} - \overrightarrow{AC}\right| = "
                    r"\sqrt{(3\sqrt{2})^2 + (-3\sqrt{2})^2} = \sqrt{18} = 3\sqrt{2}$."
                ),
            )
        ],
        common_pitfalls=[],
    )
    corrected_result = LLMRubricSynthesisOutput(
        core_concept="Tính độ dài vectơ",
        final_answer=r"$\left|2\overrightarrow{AB}-\overrightarrow{AC}\right|=6$",
        strategy_steps=["Đặt tọa độ", "Tính độ dài"],
        method_name="Tọa độ",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Tính độ dài",
                expected_outcome=(
                    r"$\left|2 \overrightarrow{AB} - \overrightarrow{AC}\right| = "
                    r"\sqrt{(3\sqrt{2})^2 + (-3\sqrt{2})^2} = \sqrt{36} = 6$."
                ),
            )
        ],
        common_pitfalls=[],
    )
    mock_llm_client.create_structured_completion.side_effect = [
        bad_result,
        corrected_result,
    ]

    service = RubricGeneratorService(
        retrieval_service=mock_retrieval_service,
        llm_client=mock_llm_client,
    )

    result = await service.generate_rubric_for_question(
        raw_problem=(
            r"Cho hình vuông $ABCD$ có cạnh bằng $3\sqrt{2}$. "
            r"Tính độ dài của vectơ $2\overrightarrow{AB}-\overrightarrow{AC}$."
        ),
        question_id="q_vector_norm",
        subject="Toán",
        grade=10,
    )

    assert (
        result.final_answer
        == r"$\left|2\overrightarrow{AB}-\overrightarrow{AC}\right|=6$"
    )
    assert mock_llm_client.create_structured_completion.await_count == 2


@pytest.mark.asyncio
async def test_self_contradicting_rag_sample_is_neither_reused_nor_shown_to_the_llm(
    mock_retrieval_service, mock_llm_client
):
    """tuteclass.site: an unconfirmed AI rubric indexed as official kept coming back."""
    poisoned = RetrievalResultItem(
        chunk_id="chunk_bad",
        doc_id="doc_bad",
        chunk_type="PARENT_DOC",
        final_score=0.97,
        vector_score=0.97,
        lexical_score=0.97,
        metadata_score=1.0,
        payload=ChunkPayload(
            doc_id="doc_bad",
            chunk_type="PARENT_DOC",
            subject="Toán",
            grade=9,
            topic="Căn bậc hai",
            raw_problem=r"Rút gọn biểu thức $A=\sqrt{12}+\sqrt{27}-\sqrt{48}$.",
            core_concept="Đưa thừa số ra ngoài dấu căn",
            final_answer=r"$A = 3\sqrt{3}$",
            checkpoints=[
                SemanticCheckpoint(
                    step_order=1,
                    name="Đưa thừa số ra ngoài",
                    expected_outcome=r"$\sqrt{12} = 2\sqrt{3}$",
                ),
                SemanticCheckpoint(
                    step_order=2,
                    name="Kết luận",
                    expected_outcome=r"$A = 1\sqrt{3} = 3$",
                ),
            ],
        ),
        raw_content="Rút gọn biểu thức",
    )
    mock_retrieval_service.retrieve_reference_rubrics.return_value = [poisoned]
    mock_llm_client.create_structured_completion.return_value = (
        LLMRubricSynthesisOutput(
            core_concept="Đưa thừa số ra ngoài dấu căn",
            final_answer=r"$A = \sqrt{3}$",
            strategy_steps=["Đưa thừa số ra ngoài rồi cộng"],
            method_name="Biến đổi căn thức",
            checkpoints=[
                SemanticCheckpoint(
                    step_order=1,
                    name="Đưa thừa số ra ngoài",
                    expected_outcome=r"$A = 2\sqrt{3} + 3\sqrt{3} - 4\sqrt{3}$",
                ),
                SemanticCheckpoint(
                    step_order=2, name="Kết luận", expected_outcome=r"$A = \sqrt{3}$"
                ),
            ],
            common_pitfalls=[],
        )
    )
    service = RubricGeneratorService(mock_retrieval_service, mock_llm_client)

    result = await service.generate_rubric_for_question(
        raw_problem=r"Rút gọn biểu thức $A=\sqrt{12}+\sqrt{27}-\sqrt{48}$.",
        question_id="q_poisoned",
        subject="Toán",
        grade=9,
    )

    mock_llm_client.create_structured_completion.assert_awaited_once()
    prompt = str(mock_llm_client.create_structured_completion.await_args)
    assert "chunk_bad" not in prompt
    assert result.matched_chunk_id is None
    assert result.final_answer == r"$A = \sqrt{3}$"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("max_score", "weights", "expected_scores"),
    [
        (1.0, [1, 2, 1], [0.25, 0.5, 0.25]),
        (1.2, [1, 2, 1], [0.3, 0.6, 0.3]),
        (1.33, [1, 2, 1], [0.33, 0.67, 0.33]),
        (10.0, [1, 2, 3, 2], [1.25, 2.5, 3.75, 2.5]),
        (1.0, [1, 1, 1], [0.5, 0.25, 0.25]),
    ],
)
async def test_rubric_generator_flexible_weight_scoring_and_prompt_metadata(
    mock_retrieval_service,
    mock_llm_client,
    max_score,
    weights,
    expected_scores,
):
    """Lean draft weight_units produce clean quarter/tenth scores when exact and natural 2-decimal splits for odd scores."""
    mock_retrieval_service.retrieve_reference_rubrics.return_value = []
    mock_llm_client.create_structured_completion.return_value = LLMRubricDraftOutput(
        core_concept="Phương trình chứa căn",
        final_answer="$x = 5$",
        method_name="Bình phương hai vế",
        checkpoints=[
            LLMRubricCheckpointDraft(
                step_order=idx + 1,
                name=f"Mốc {idx + 1}",
                expected_outcome=f"$x_{idx + 1} = {idx + 1}$",
                weight_units=w,
            )
            for idx, w in enumerate(weights)
        ],
        common_pitfalls=["Quên điều kiện $x \\ge 2$"],
    )

    service = RubricGeneratorService(mock_retrieval_service, mock_llm_client)
    result = await service.generate_rubric_for_question(
        raw_problem=r"Giải phương trình $\sqrt{2x-1}=x-2$.",
        question_id="q_flex",
        subject="Vật lý",
        grade=9,
        max_score=max_score,
    )

    cps = result.solution_method.checkpoints
    assert [cp.max_score for cp in cps] == expected_scores
    assert round(sum(cp.max_score for cp in cps), 2) == max_score
    assert abs(sum(cp.relative_weight or 0.0 for cp in cps) - 1.0) <= 1e-5
    messages = mock_llm_client.create_structured_completion.await_args.kwargs[
        "messages"
    ]
    assert "Vật lý lớp 9" in messages[0]["content"]
    assert "Trung học Cơ sở" in messages[0]["content"]
    assert f"{max_score:g} điểm" not in messages[1]["content"]


@pytest.mark.asyncio
async def test_partial_credit_grading_clean_and_fractional_steps_with_taxonomy():
    """AI emits only categorical status; system deterministically computes partial/zero scores while keeping taxonomy."""
    from app.schemas.chunk import SolutionMethod
    from app.schemas.essay_grading import (
        ExtractedStudentStep,
        MathErrorCategory,
        ReviewRiskLevel,
        StepEvaluationStatus,
    )
    from app.services.essay_grading.llm_adjudicator import (
        LLMAdjudicationResponse,
        LLMAdjudicator,
        LLMStepDecision,
        LLMStepErrorDraft,
    )
    from app.services.essay_grading.step_alignment_service import StepAlignmentService

    assert "credit_ratio" not in LLMStepDecision.model_fields

    client = AsyncMock()
    client.create_structured_completion.return_value = LLMAdjudicationResponse(
        decisions=[
            LLMStepDecision(
                checkpoint_step_order=1,
                status=StepEvaluationStatus.CORRECT,
                student_evidence="$x \\ge 2$",
                feedback="Đặt đúng điều kiện.",
                confidence=0.95,
            ),
            LLMStepDecision(
                checkpoint_step_order=2,
                status=StepEvaluationStatus.PARTIAL_CORRECT,
                is_first_meaningful_error=True,
                student_evidence="$x^2 - 6x + 5 = 0 \\Rightarrow x = 2, x = 3$",
                feedback="Bình phương đúng phương trình bậc hai nhưng nhầm nghiệm.",
                confidence=0.82,
                errors=[
                    LLMStepErrorDraft(
                        error_code="ARITHMETIC_BASIC_ERROR",
                        category=MathErrorCategory.CALCULATION_ERROR,
                        evidence="Giải $x^2 - 6x + 5 = 0$ ra $x = 2, x = 3$",
                        expected_correction="$x = 1$ hoặc $x = 5$",
                    )
                ],
            ),
            LLMStepDecision(
                checkpoint_step_order=3,
                status=StepEvaluationStatus.PARTIAL_CORRECT,
                student_evidence="Nhận $x = 3$",
                feedback="Có đối chiếu điều kiện nhưng kết luận thiếu ý.",
                confidence=0.9,
            ),
            LLMStepDecision(
                checkpoint_step_order=4,
                status=StepEvaluationStatus.CALCULATION_ERROR,
                student_evidence="$2 + 3 = 6$",
                feedback="Tính sai phép cộng.",
                confidence=0.95,
            ),
        ],
        reasoning_summary="Học sinh bình phương đúng nhưng giải nhầm nghiệm phương trình bậc hai.",
    )
    method = SolutionMethod(
        method_id="M01",
        method_name="Bình phương hai vế",
        is_primary=True,
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Điều kiện",
                expected_outcome="$x \\ge 2$",
                max_score=0.25,
            ),
            SemanticCheckpoint(
                step_order=2,
                name="Bình phương và giải phương trình",
                expected_outcome="$x^2 - 6x + 5 = 0 \\Leftrightarrow x = 1 \\lor x = 5$",
                max_score=0.5,
            ),
            SemanticCheckpoint(
                step_order=3,
                name="Đối chiếu và kết luận",
                expected_outcome="$x = 5$",
                max_score=0.33,
            ),
            SemanticCheckpoint(
                step_order=4,
                name="Kiểm tra phụ",
                expected_outcome="$2 + 3 = 5$",
                max_score=0.5,
            ),
        ],
    )

    result = await StepAlignmentService(LLMAdjudicator(client)).evaluate_steps_with_llm(
        raw_problem=r"Giải $\sqrt{2x-1}=x-2$.",
        student_steps=[
            ExtractedStudentStep(step_index=1, raw_text="ĐK: x >= 2"),
            ExtractedStudentStep(
                step_index=2, raw_text="x^2 - 6x + 5 = 0 => x = 2, x = 3"
            ),
        ],
        reference_method=method,
        max_possible_score=1.58,
    )

    # Step 1: full 0.25; Step 2: PARTIAL_CORRECT on 0.5 -> 0.25; Step 3: PARTIAL_CORRECT on 0.33 -> 0.16; Step 4: CALCULATION_ERROR -> 0.0
    assert [s.awarded_score for s in result.step_evaluations] == [0.25, 0.25, 0.16, 0.0]
    assert [s.deduction for s in result.step_evaluations] == [0.0, 0.25, 0.17, 0.5]
    assert result.suggested_score == 0.66
    assert len(result.step_evaluations[1].errors) == 1
    assert result.step_evaluations[1].errors[0].error_code == "ARITHMETIC_BASIC_ERROR"
    assert result.review_status == ReviewRiskLevel.MEDIUM_RISK_REVIEW_RECOMMENDED
    # Adjudicator prompt must NOT expose step point scores to the LLM
    prompt_messages = client.create_structured_completion.await_args.kwargs["messages"]
    assert "(0.5 điểm)" not in prompt_messages[0]["content"]
    assert "(0.33 điểm)" not in prompt_messages[0]["content"]


def test_generate_rubric_request_accepts_null_question_id():
    """Standalone BackEnd requests with null/blank question_id default cleanly to 'custom_q'."""
    from app.schemas.essay_grading_http import GenerateRubricRequest

    req_null = GenerateRubricRequest.model_validate(
        {"question_content": "Giải $x+1=0$", "max_score": 1.0, "question_id": None}
    )
    req_blank = GenerateRubricRequest.model_validate(
        {"question_content": "Giải $x+1=0$", "max_score": 1.0, "question_id": "  "}
    )
    assert req_null.question_id == "custom_q"
    assert req_blank.question_id == "custom_q"


@pytest.mark.asyncio
async def test_atomic_step_partial_status_downgraded_when_clamped_to_zero():
    """Atomic <=0.25 step must never emit PARTIAL_CORRECT with 0.0 awarded score."""
    from app.schemas.chunk import SolutionMethod
    from app.schemas.essay_grading import ExtractedStudentStep, StepEvaluationStatus
    from app.services.essay_grading.llm_adjudicator import (
        LLMAdjudicationResponse,
        LLMAdjudicator,
        LLMStepDecision,
    )
    from app.services.essay_grading.step_alignment_service import StepAlignmentService

    client = AsyncMock()
    client.create_structured_completion.return_value = LLMAdjudicationResponse(
        decisions=[
            LLMStepDecision(
                checkpoint_step_order=1,
                status=StepEvaluationStatus.PARTIAL_CORRECT,
                student_evidence="$x > 2$",
                feedback="Thiếu dấu bằng trong điều kiện xác định.",
                confidence=0.9,
            )
        ],
        reasoning_summary="Thiếu dấu bằng trong điều kiện.",
    )
    method = SolutionMethod(
        method_id="M01",
        method_name="Chuẩn",
        is_primary=True,
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Điều kiện",
                expected_outcome="$x \\ge 2$",
                max_score=0.25,
            )
        ],
    )

    result = await StepAlignmentService(LLMAdjudicator(client)).evaluate_steps_with_llm(
        raw_problem=r"Đặt ĐK $\sqrt{2x-1}=x-2$.",
        student_steps=[ExtractedStudentStep(step_index=1, raw_text="x > 2")],
        reference_method=method,
        max_possible_score=0.25,
    )

    step = result.step_evaluations[0]
    assert step.awarded_score == 0.0
    assert step.deduction == 0.25
    assert step.status == StepEvaluationStatus.LOGIC_ERROR


def test_calculate_step_max_scores_preserves_zero_point_teacher_step():
    """Rescaling custom scores with a 0-point step keeps that step at 0 instead of giving it weight 1."""
    from app.services.essay_grading.step_alignment_service import StepAlignmentService

    cps = [
        SemanticCheckpoint(
            step_order=1, name="Ghi chú", expected_outcome="A", max_score=0.0
        ),
        SemanticCheckpoint(
            step_order=2, name="Bước 1", expected_outcome="B", max_score=0.5
        ),
        SemanticCheckpoint(
            step_order=3, name="Bước 2", expected_outcome="C", max_score=0.5
        ),
    ]
    assert StepAlignmentService.calculate_step_max_scores(cps, 2.0) == [0.0, 1.0, 1.0]


def test_to_synthesis_output_guards_whitespace_only_checkpoint_fields():
    """Whitespace-only draft fields fall back cleanly instead of producing empty strings."""
    from app.services.essay_grading.rubric_generator import (
        LLMRubricCheckpointDraft,
        LLMRubricDraftOutput,
        _to_synthesis_output,
    )

    draft = LLMRubricDraftOutput(
        core_concept="Phương trình",
        method_name="   ",
        checkpoints=[
            LLMRubricCheckpointDraft(
                step_order=1, name="   ", expected_outcome="   ", weight_units=2
            )
        ],
        final_answer="$x = 1$",
    )
    out = _to_synthesis_output(draft)
    assert out.method_name == "Phương pháp giải chuẩn"
    assert out.checkpoints[0].name == "Bước 1"
    assert out.checkpoints[0].expected_outcome == "Bước 1"


@pytest.mark.parametrize(
    ("subject", "expected"),
    [
        ("Toán", "math"),
        ("Toán học", "math"),
        (None, "math"),
        ("Vật lý", "physics"),
        ("Vật lí", "physics"),
        ("Hóa học", "chemistry"),
        ("Hoá học", "chemistry"),
        ("Địa lý", "social"),
        ("Lịch sử và Địa lí", "social"),
        ("Giáo dục kinh tế và pháp luật", "social"),
        ("Ngữ văn", "literature"),
        ("Tiếng Việt", "literature"),
        ("Tiếng Anh", "foreign_language"),
        ("Anh văn", "foreign_language"),
        ("Sinh học", "biology"),
        ("Tin học", "informatics"),
        ("Khoa học tự nhiên", "science"),
        ("Âm nhạc", "generic"),
    ],
)
def test_normalize_subject_maps_vietnamese_variants(subject, expected):
    from app.services.essay_grading.rubric_generator import _normalize_subject

    assert _normalize_subject(subject) == expected


@pytest.mark.parametrize(
    ("max_score", "marker"),
    [
        (0.5, "Câu nhỏ"),
        (1.0, "Câu vừa"),
        (1.33, "Câu vừa"),
        (2.5, "Câu lớn"),
        (5.0, "Câu rất lớn"),
    ],
)
def test_question_scale_hint_is_qualitative(max_score, marker):
    from app.services.essay_grading.rubric_generator import _question_scale_hint

    hint = _question_scale_hint(max_score)
    assert hint.startswith(marker)
    assert f"{max_score:g} điểm" not in hint


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("subject", "present", "absent"),
    [
        ("Toán", "QUY ƯỚC CHẤM RIÊNG MÔN TOÁN", "QUY ƯỚC CHẤM RIÊNG MÔN VẬT LÝ"),
        ("Vật lý", "QUY ƯỚC CHẤM RIÊNG MÔN VẬT LÝ", "QUY ƯỚC CHẤM RIÊNG MÔN TOÁN"),
        ("Hóa học", "QUY ƯỚC CHẤM RIÊNG MÔN HÓA HỌC", "QUY ƯỚC CHẤM RIÊNG MÔN TOÁN"),
    ],
)
async def test_rubric_prompt_injects_only_matching_subject_rules_and_scale(
    mock_retrieval_service, mock_llm_client, subject, present, absent
):
    mock_retrieval_service.retrieve_reference_rubrics.return_value = []
    mock_llm_client.create_structured_completion.return_value = LLMRubricDraftOutput(
        core_concept="Khái niệm",
        final_answer="$x = 2$",
        checkpoints=[
            LLMRubricCheckpointDraft(
                step_order=1, name="Kết quả", expected_outcome="$x = 2$"
            )
        ],
    )

    service = RubricGeneratorService(mock_retrieval_service, mock_llm_client)
    await service.generate_rubric_for_question(
        raw_problem="Đề bài kiểm tra.",
        subject=subject,
        grade=11,
        max_score=2.5,
    )

    messages = mock_llm_client.create_structured_completion.await_args.kwargs[
        "messages"
    ]
    system_prompt, user_prompt = messages[0]["content"], messages[1]["content"]
    assert present in system_prompt
    assert absent not in system_prompt
    assert "Quy mô câu: Câu lớn" in user_prompt
    assert "2.5 điểm" not in user_prompt
