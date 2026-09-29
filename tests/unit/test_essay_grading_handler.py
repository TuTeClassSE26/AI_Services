"""Unit tests for EssayGradingHandler in the worker pipeline."""

import pytest
from unittest.mock import AsyncMock, MagicMock

from app.schemas.chunk import ChunkPayload, SemanticCheckpoint
from app.schemas.essay_grading import (
    ESSAY_GRADING_COMPLETED_ROUTING_KEY,
    ESSAY_GRADING_FAILED_ROUTING_KEY,
    EssayGradingRequested,
    ExtractedStudentStep,
    ReviewRiskLevel,
    StepEvaluationStatus,
    StudentWorkExtraction,
)
from app.services.essay_grading.retrieval_service import RetrievalResultItem
from app.workers.handlers.essay_grading_handler import EssayGradingHandler


@pytest.fixture
def fake_rubric_item() -> RetrievalResultItem:
    payload = ChunkPayload(
        doc_id="TOAN_12_C01_B01_001",
        chunk_type="PARENT_DOC",
        subject="Toán",
        grade=12,
        topic="Biến ngẫu nhiên",
        core_concept="Biến ngẫu nhiên rời rạc",
        final_answer="0.88",
        raw_problem="Đề bài mẫu",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Biến cố đối",
                expected_outcome="P(E)=1-P(X=0)=0.88",
                is_mandatory=True,
            ),
            SemanticCheckpoint(
                step_order=2,
                name="Kết luận",
                expected_outcome="0.88",
                is_mandatory=True,
            ),
        ],
    )
    return RetrievalResultItem(
        chunk_id="TOAN_12_C01_B01_001",
        doc_id="TOAN_12_C01_B01_001",
        chunk_type="PARENT_DOC",
        final_score=0.95,
        vector_score=0.92,
        lexical_score=1.0,
        metadata_score=1.0,
        payload=payload,
        raw_content="Content mẫu",
    )


@pytest.mark.asyncio
async def test_essay_grading_handler_happy_path(fake_rubric_item: RetrievalResultItem):
    # Mock services
    retrieval_mock = AsyncMock()
    retrieval_mock.retrieve_reference_rubrics.return_value = [fake_rubric_item]

    step_alignment_mock = AsyncMock()
    from app.schemas.essay_grading import EssayGradingResult, StepEvaluation

    mock_result = EssayGradingResult(
        submission_id="SUB_TEST_01",
        question_id="Q_TEST_01",
        reference_id="TOAN_12_C01_B01_001",
        reference_version=1,
        max_possible_score=1.0,
        suggested_score=1.0,
        step_evaluations=[
            StepEvaluation(
                step_index=1,
                status=StepEvaluationStatus.CORRECT,
                deduction=0.0,
                feedback="Đúng",
            )
        ],
        review_status=ReviewRiskLevel.LOW_RISK_READY_FOR_QUICK_APPROVAL,
    )
    step_alignment_mock.evaluate_steps_tiered.return_value = mock_result
    step_alignment_mock.evaluate_steps_with_llm.return_value = mock_result

    publisher_mock = AsyncMock()
    handler = EssayGradingHandler(
        retrieval_service=retrieval_mock,
        step_alignment_service=step_alignment_mock,
        event_publisher=publisher_mock,
    )

    from uuid import uuid4

    job_id = uuid4()
    job = EssayGradingRequested(
        job_id=job_id,
        correlation_id="CORR_01",
        submission_id="SUB_TEST_01",
        question_id="Q_TEST_01",
        subject="Toán",
        grade=12,
        max_possible_score=1.0,
        student_work=StudentWorkExtraction(
            submission_id="SUB_TEST_01",
            question_id="Q_TEST_01",
            steps=[ExtractedStudentStep(step_index=1, raw_text="P(E) = 0.88")],
        ),
    )

    # Act
    await handler.handle(job)

    # Assert
    publisher_mock.publish.assert_called_once()
    routing_key, event = publisher_mock.publish.call_args[0]
    assert routing_key == ESSAY_GRADING_COMPLETED_ROUTING_KEY
    assert event.job_id == job_id
    assert event.result.suggested_score == 1.0


@pytest.mark.asyncio
async def test_essay_grading_handler_terminal_failure():
    retrieval_mock = AsyncMock()
    step_alignment_mock = MagicMock()
    publisher_mock = AsyncMock()

    handler = EssayGradingHandler(
        retrieval_service=retrieval_mock,
        step_alignment_service=step_alignment_mock,
        event_publisher=publisher_mock,
    )

    from uuid import uuid4

    job_id = uuid4()
    job = EssayGradingRequested(
        job_id=job_id,
        correlation_id="CORR_01",
        submission_id="SUB_TEST_01",
        question_id="Q_TEST_01",
        subject="Toán",
        grade=12,
        max_possible_score=1.0,
        student_work=StudentWorkExtraction(
            submission_id="SUB_TEST_01",
            question_id="Q_TEST_01",
            steps=[ExtractedStudentStep(step_index=1, raw_text="Test")],
        ),
    )

    # Act
    await handler.handle_terminal_failure(job, RuntimeError("Critical failure"))

    # Assert
    publisher_mock.publish.assert_called_once()
    routing_key, event = publisher_mock.publish.call_args[0]
    assert routing_key == ESSAY_GRADING_FAILED_ROUTING_KEY
    assert event.job_id == job_id
    assert event.error_code == "RuntimeError"
    assert event.error_message == "Critical failure"


@pytest.mark.asyncio
async def test_essay_grading_handler_with_teacher_provided_rubric():
    retrieval_mock = AsyncMock()
    step_alignment_mock = AsyncMock()
    publisher_mock = AsyncMock()

    from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
    from app.schemas.essay_grading import EssayGradingResult, StepEvaluation

    mock_result = EssayGradingResult(
        submission_id="SUB_TEACHER_01",
        question_id="Q_TEACHER_01",
        reference_id="M_TEACHER",
        reference_version=1,
        max_possible_score=2.0,
        suggested_score=2.0,
        step_evaluations=[
            StepEvaluation(
                step_index=1,
                status=StepEvaluationStatus.CORRECT,
                deduction=0.0,
                feedback="Chính xác",
            )
        ],
        review_status=ReviewRiskLevel.LOW_RISK_READY_FOR_QUICK_APPROVAL,
    )
    step_alignment_mock.evaluate_steps_tiered.return_value = mock_result

    handler = EssayGradingHandler(
        retrieval_service=retrieval_mock,
        step_alignment_service=step_alignment_mock,
        event_publisher=publisher_mock,
    )

    from uuid import uuid4

    job = EssayGradingRequested(
        job_id=uuid4(),
        correlation_id="CORR_TEACHER",
        submission_id="SUB_TEACHER_01",
        question_id="Q_TEACHER_01",
        subject="Toán",
        grade=10,
        max_possible_score=2.0,
        reference_method=SolutionMethod(
            method_id="M_TEACHER",
            method_name="Barem riêng của GV",
            checkpoints=[
                SemanticCheckpoint(
                    step_order=1,
                    name="Bước 1",
                    expected_outcome="x = 1",
                    is_mandatory=True,
                )
            ],
        ),
        student_work=StudentWorkExtraction(
            submission_id="SUB_TEACHER_01",
            question_id="Q_TEACHER_01",
            steps=[ExtractedStudentStep(step_index=1, raw_text="x = 1")],
        ),
    )

    await handler.handle(job)

    # Retrieval should be bypassed
    retrieval_mock.retrieve_reference_rubrics.assert_not_called()
    publisher_mock.publish.assert_called_once()
    routing_key, event = publisher_mock.publish.call_args[0]
    assert routing_key == ESSAY_GRADING_COMPLETED_ROUTING_KEY
    assert event.score == 2.0


@pytest.mark.asyncio
async def test_essay_grading_handler_dynamic_rubric_generation_fallback():
    retrieval_mock = AsyncMock()
    retrieval_mock.retrieve_reference_rubrics.return_value = []  # No exact RAG match

    rubric_gen_mock = AsyncMock()
    from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
    from app.services.essay_grading.rubric_generator import GeneratedRubricResult

    gen_result = GeneratedRubricResult(
        question_id="Q_DYNAMIC_01",
        raw_problem="Đề bài tổng hợp",
        solution_method=SolutionMethod(
            method_id="M_SYNTH",
            method_name="Phương pháp tổng hợp",
            checkpoints=[
                SemanticCheckpoint(
                    step_order=1,
                    name="Bước 1",
                    expected_outcome="y = 2x",
                    is_mandatory=True,
                )
            ],
        ),
    )
    rubric_gen_mock.generate_rubric_for_question.return_value = gen_result

    step_alignment_mock = AsyncMock()
    from app.schemas.essay_grading import EssayGradingResult, StepEvaluation

    mock_result = EssayGradingResult(
        submission_id="SUB_DYN_01",
        question_id="Q_DYNAMIC_01",
        reference_id="M_SYNTH",
        reference_version=1,
        max_possible_score=1.0,
        suggested_score=1.0,
        step_evaluations=[
            StepEvaluation(
                step_index=1,
                status=StepEvaluationStatus.CORRECT,
                deduction=0.0,
                feedback="Đúng",
            )
        ],
        review_status=ReviewRiskLevel.LOW_RISK_READY_FOR_QUICK_APPROVAL,
    )
    step_alignment_mock.evaluate_steps_tiered.return_value = mock_result

    publisher_mock = AsyncMock()
    handler = EssayGradingHandler(
        retrieval_service=retrieval_mock,
        step_alignment_service=step_alignment_mock,
        event_publisher=publisher_mock,
        rubric_generator=rubric_gen_mock,
    )

    from uuid import uuid4

    job = EssayGradingRequested(
        job_id=uuid4(),
        correlation_id="CORR_DYN",
        submission_id="SUB_DYN_01",
        question_id="Q_DYNAMIC_01",
        subject="Toán",
        grade=10,
        max_possible_score=1.0,
        student_work=StudentWorkExtraction(
            submission_id="SUB_DYN_01",
            question_id="Q_DYNAMIC_01",
            steps=[ExtractedStudentStep(step_index=1, raw_text="y = 2x")],
        ),
    )

    await handler.handle(job)

    rubric_gen_mock.generate_rubric_for_question.assert_called_once()
    publisher_mock.publish.assert_called_once()
    routing_key, event = publisher_mock.publish.call_args[0]
    assert routing_key == ESSAY_GRADING_COMPLETED_ROUTING_KEY
    assert event.result.is_auto_generated_rubric is True


def test_rubric_cache_lru_and_ttl():
    from app.services.essay_grading.retrieval_service import RubricCache

    cache = RubricCache(maxsize=2, ttl_seconds=0.5)
    cache.set("k1", [])
    cache.set("k2", [])
    assert cache.get("k1") == []
    assert cache.get("k2") == []

    # Exceed maxsize
    cache.set("k3", [])
    assert cache.get("k1") is None  # Evicted LRU
    assert cache.get("k2") == []
    assert cache.get("k3") == []


@pytest.mark.asyncio
async def test_step_alignment_tiered_fast_path():
    from app.schemas.chunk import SolutionMethod, SemanticCheckpoint
    from app.services.essay_grading.step_alignment_service import StepAlignmentService

    method = SolutionMethod(
        method_id="M01",
        method_name="Chuẩn",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Bước 1",
                expected_outcome="x = 2",
                is_mandatory=True,
            )
        ],
    )
    student_steps = [
        ExtractedStudentStep(step_index=1, raw_text="Ta có x = 2", latex_content="x = 2")
    ]

    service = StepAlignmentService(adjudicator=None)
    result = await service.evaluate_steps_tiered(
        raw_problem="Giải pt",
        student_steps=student_steps,
        reference_method=method,
        max_possible_score=2.0,
    )
    assert result.suggested_score == 2.0
    assert result.tier1_fully_resolved is True
    assert result.llm_adjudication_used is False
