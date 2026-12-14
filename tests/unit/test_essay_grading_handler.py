"""Unit tests for EssayGradingHandler in the worker pipeline."""

import json
from unittest.mock import AsyncMock

import pytest
from app.schemas.chunk import ChunkPayload, SemanticCheckpoint
from app.schemas.essay_grading import (
    ESSAY_GRADING_COMPLETED_ROUTING_KEY,
    ESSAY_GRADING_FAILED_ROUTING_KEY,
    SUBMISSION_GRADING_COMPLETED_ROUTING_KEY,
    EssayGradingRequested,
    ExtractedStudentStep,
    ReviewRiskLevel,
    StepEvaluationStatus,
    StudentWorkExtraction,
    SubmissionGradingRequested,
    SubmissionQuestionAnswer,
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
async def test_essay_grading_handler_happy_path():
    pipeline_mock = AsyncMock()
    from app.schemas.essay_grading import EssayGradingResult, StepEvaluation

    mock_result = EssayGradingResult(
        submission_id="11111111-1111-1111-1111-111111111111",
        question_id="22222222-2222-2222-2222-222222222222",
        reference_id="TOAN_12_C01_B01_001",
        reference_version=1,
        max_possible_score=1.0,
        suggested_score=1.0,
        step_evaluations=[
            StepEvaluation(
                step_index=1,
                step_name="Solve equation",
                status=StepEvaluationStatus.CORRECT,
                deduction=0.0,
                feedback="Đúng",
            )
        ],
        review_status=ReviewRiskLevel.LOW_RISK_READY_FOR_QUICK_APPROVAL,
    )
    pipeline_mock.grade_single_question.return_value = mock_result

    publisher_mock = AsyncMock()
    handler = EssayGradingHandler(
        pipeline=pipeline_mock,
        event_publisher=publisher_mock,
    )

    from uuid import uuid4

    job_id = uuid4()
    job = EssayGradingRequested(
        job_id=job_id,
        correlation_id="CORR_01",
        submission_id="11111111-1111-1111-1111-111111111111",
        question_id="22222222-2222-2222-2222-222222222222",
        subject="Toán",
        grade=12,
        max_possible_score=1.0,
        student_work=StudentWorkExtraction(
            submission_id="11111111-1111-1111-1111-111111111111",
            question_id="22222222-2222-2222-2222-222222222222",
            steps=[ExtractedStudentStep(step_index=1, raw_text="P(E) = 0.88")],
        ),
    )

    # Act
    await handler.handle(job)

    # Assert
    pipeline_mock.grade_single_question.assert_called_once()
    publisher_mock.publish.assert_called_once()
    routing_key, event = publisher_mock.publish.call_args[0]
    assert routing_key == ESSAY_GRADING_COMPLETED_ROUTING_KEY
    assert event.job_id == job_id
    assert event.score == 1.0
    assert json.loads(event.rubric_breakdown)[0]["step_name"] == "Solve equation"
    assert (
        json.loads(event.step_alignment_details)["stepEvaluations"][0]["stepName"]
        == "Solve equation"
    )


@pytest.mark.asyncio
async def test_essay_grading_handler_terminal_failure():
    pipeline_mock = AsyncMock()
    publisher_mock = AsyncMock()

    handler = EssayGradingHandler(
        pipeline=pipeline_mock,
        event_publisher=publisher_mock,
    )

    from uuid import uuid4

    job_id = uuid4()
    job = EssayGradingRequested(
        job_id=job_id,
        correlation_id="CORR_01",
        submission_id="11111111-1111-1111-1111-111111111111",
        question_id="22222222-2222-2222-2222-222222222222",
        subject="Toán",
        grade=12,
        max_possible_score=1.0,
        student_work=StudentWorkExtraction(
            submission_id="11111111-1111-1111-1111-111111111111",
            question_id="22222222-2222-2222-2222-222222222222",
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
async def test_submission_batch_handler_publishes_completed_event_for_multiple_questions():
    from uuid import uuid4

    from app.schemas.essay_grading import EssayGradingResult, StepEvaluation

    submission_id = uuid4()
    question_id_1 = uuid4()
    question_id_2 = uuid4()

    pipeline_mock = AsyncMock()
    pipeline_mock.grade_submission_batch.return_value = [
        EssayGradingResult(
            submission_id=str(submission_id),
            question_id=str(question_id_1),
            reference_id="REF_Q1",
            reference_version=1,
            max_possible_score=4.0,
            suggested_score=3.5,
            step_evaluations=[
                StepEvaluation(
                    step_index=1,
                    status=StepEvaluationStatus.CORRECT,
                    deduction=0.0,
                    feedback="Đúng",
                )
            ],
            overall_feedback="Câu 1 ổn",
        ),
        EssayGradingResult(
            submission_id=str(submission_id),
            question_id=str(question_id_2),
            reference_id="REF_Q2",
            reference_version=1,
            max_possible_score=6.0,
            suggested_score=5.0,
            step_evaluations=[
                StepEvaluation(
                    step_index=1,
                    status=StepEvaluationStatus.LOGIC_ERROR,
                    deduction=1.0,
                    feedback="Thiếu kết luận",
                )
            ],
            overall_feedback="Câu 2 thiếu kết luận",
        ),
    ]

    publisher_mock = AsyncMock()
    handler = EssayGradingHandler(
        pipeline=pipeline_mock,
        event_publisher=publisher_mock,
    )

    job_id = uuid4()
    job = SubmissionGradingRequested(
        job_id=job_id,
        submissionId=str(submission_id),
        studentId="student-01",
        assignmentId="assignment-01",
        questions=[
            SubmissionQuestionAnswer(
                questionId=str(question_id_1),
                questionText="Tính tích phân.",
                maxScore=4.0,
                studentAnswer=StudentWorkExtraction(
                    submission_id=str(submission_id),
                    question_id=str(question_id_1),
                    steps=[
                        ExtractedStudentStep(step_index=1, raw_text="Lời giải câu 1")
                    ],
                ),
            ),
            SubmissionQuestionAnswer(
                questionId=str(question_id_2),
                questionText="Giải phương trình.",
                maxScore=6.0,
                studentAnswer=StudentWorkExtraction(
                    submission_id=str(submission_id),
                    question_id=str(question_id_2),
                    steps=[
                        ExtractedStudentStep(step_index=1, raw_text="Lời giải câu 2")
                    ],
                ),
            ),
        ],
    )

    await handler.handle_submission_batch(job)

    pipeline_mock.grade_submission_batch.assert_awaited_once()
    grading_inputs = pipeline_mock.grade_submission_batch.call_args.args[0]
    assert [item.question_id for item in grading_inputs] == [
        str(question_id_1),
        str(question_id_2),
    ]

    publisher_mock.publish.assert_awaited_once()
    routing_key, event = publisher_mock.publish.call_args.args
    assert routing_key == SUBMISSION_GRADING_COMPLETED_ROUTING_KEY
    assert event.job_id == job_id
    assert event.submission_id == submission_id
    assert event.student_id == "student-01"
    assert event.total_score == 8.5
    assert event.total_max_score == 10.0

    event_payload = event.model_dump(mode="json")
    assert event_payload["submissionId"] == str(submission_id)
    assert event_payload["totalScore"] == 8.5
    assert event_payload["totalMaxScore"] == 10.0
    assert len(event_payload["gradedQuestions"]) == 2
    assert event_payload["gradedQuestions"][0]["questionId"] == str(question_id_1)
    assert event_payload["gradedQuestions"][1]["questionId"] == str(question_id_2)


def test_submission_grading_requested_accepts_backend_submission_level_payload():
    from uuid import uuid4

    assignment_id = uuid4()
    submission_id = uuid4()
    question_id = uuid4()

    job = SubmissionGradingRequested.model_validate(
        {
            "job_type": "ai.submission.grading",
            "assignment_id": str(assignment_id),
            "submission_id": str(submission_id),
            "questions": [
                {
                    "question_id": str(question_id),
                    "question_text": "Giải phương trình x + 1 = 2.",
                    "max_possible_score": 2.0,
                    "student_work": {
                        "submission_id": str(submission_id),
                        "question_id": str(question_id),
                        "steps": [{"step_index": 1, "raw_text": "x = 1"}],
                    },
                }
            ],
        }
    )

    assert job.job_type == "ai.submission.grading"
    assert job.assignment_id == str(assignment_id)
    assert job.submission_id == str(submission_id)
    assert len(job.questions) == 1
    assert job.questions[0].question_id == str(question_id)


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
    from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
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
        ExtractedStudentStep(
            step_index=1, raw_text="Ta có x = 2", latex_content="x = 2"
        )
    ]

    service = StepAlignmentService(adjudicator=None)
    with pytest.raises(RuntimeError, match="positional"):
        await service.evaluate_steps_tiered(
            raw_problem="Solve",
            student_steps=student_steps,
            reference_method=method,
            max_possible_score=2.0,
        )


@pytest.mark.asyncio
async def test_batch_rubric_generation_handler_contract():
    from uuid import uuid4

    from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
    from app.schemas.essay_grading import (
        RUBRIC_BATCH_GENERATION_COMPLETED_ROUTING_KEY,
        BatchRubricGenerationRequested,
        BatchRubricQuestionItem,
    )
    from app.services.essay_grading.rubric_generator import GeneratedRubricResult

    batch_job_id = str(uuid4())
    question_id = str(uuid4())

    job = BatchRubricGenerationRequested(
        batch_job_id=batch_job_id,
        questions=[
            BatchRubricQuestionItem(
                question_id=question_id,
                question_content="Cho phương trình x^2 - 4x + 2 = 0. Giải phương trình.",
                max_score=10.0,
                subject="Toán",
                grade=10,
                topic="Phương trình bậc hai",
            )
        ],
    )

    mock_generator = AsyncMock()
    mock_generator.generate_rubrics_batch.return_value = [
        GeneratedRubricResult(
            question_id=question_id,
            raw_problem="Cho phương trình x^2 - 4x + 2 = 0.",
            rubric_id=str(uuid4()),
            is_official=False,
            core_concept="Giải phương trình bậc hai",
            final_answer="x = 2 ± √2",
            strategy_steps=["Tính Delta", "Suy ra nghiệm"],
            common_pitfalls=["Nhầm dấu"],
            solution_method=SolutionMethod(
                method_id="M01",
                method_name="Biệt thức Delta",
                is_primary=True,
                checkpoints=[
                    SemanticCheckpoint(
                        step_order=1,
                        name="Biệt thức",
                        expected_outcome="Delta=8",
                        criteria="Tính đúng Delta",
                        max_score=4.0,
                    ),
                    SemanticCheckpoint(
                        step_order=2,
                        name="Nghiệm",
                        expected_outcome="x=2±√2",
                        criteria="Rút gọn đúng",
                        max_score=6.0,
                    ),
                ],
            ),
            methods=[
                SolutionMethod(
                    method_id="M01",
                    method_name="Biệt thức Delta",
                    is_primary=True,
                    checkpoints=[
                        SemanticCheckpoint(
                            step_order=1,
                            name="Biệt thức",
                            expected_outcome="Delta=8",
                            criteria="Tính đúng Delta",
                            max_score=4.0,
                        ),
                        SemanticCheckpoint(
                            step_order=2,
                            name="Nghiệm",
                            expected_outcome="x=2±√2",
                            criteria="Rút gọn đúng",
                            max_score=6.0,
                        ),
                    ],
                )
            ],
        )
    ]

    publisher_mock = AsyncMock()
    handler = EssayGradingHandler(
        pipeline=AsyncMock(),
        event_publisher=publisher_mock,
        rubric_generator=mock_generator,
    )

    # Act
    await handler.handle_batch_rubric_generation(job)

    # Assert
    publisher_mock.publish.assert_called_once()
    routing_key, event = publisher_mock.publish.call_args[0]
    assert routing_key == RUBRIC_BATCH_GENERATION_COMPLETED_ROUTING_KEY

    event_payload = event.model_dump(mode="json")
    assert "eventId" in event_payload
    assert event_payload["status"] == "COMPLETED"
    assert len(event_payload["rubrics"]) == 1

    rubric_item = event_payload["rubrics"][0]
    assert rubric_item["questionId"] == question_id
    assert "rubricId" in rubric_item
    assert rubric_item["isOfficial"] is False
    assert rubric_item["coreConcept"] == "Giải phương trình bậc hai"
    assert rubric_item["finalAnswer"] == "x = 2 ± √2"
    assert len(rubric_item["methods"]) == 1

    cps = rubric_item["methods"][0]["checkpoints"]
    assert len(cps) == 2
    assert cps[0]["stepOrder"] == 1
    assert cps[0]["criteria"] == "Tính đúng Delta"
    assert cps[0]["maxScore"] == 4.0


def _two_question_submission_job():
    from uuid import uuid4

    submission_id = uuid4()
    question_ids = [uuid4(), uuid4()]
    job = SubmissionGradingRequested(
        job_id=uuid4(),
        submissionId=str(submission_id),
        studentId="student-01",
        assignmentId="assignment-01",
        questions=[
            SubmissionQuestionAnswer(
                questionId=str(question_id),
                questionText=f"Câu {index}",
                maxScore=5.0,
                studentAnswer=StudentWorkExtraction(
                    submission_id=str(submission_id),
                    question_id=str(question_id),
                    steps=[ExtractedStudentStep(step_index=1, raw_text="Lời giải")],
                ),
            )
            for index, question_id in enumerate(question_ids, start=1)
        ],
    )
    return job, submission_id, question_ids


@pytest.mark.asyncio
async def test_submission_batch_keeps_graded_questions_when_one_question_fails():
    from app.schemas.essay_grading import EssayGradingResult

    job, submission_id, (ok_id, failed_id) = _two_question_submission_job()
    pipeline_mock = AsyncMock()
    pipeline_mock.grade_submission_batch.return_value = [
        EssayGradingResult(
            submission_id=str(submission_id),
            question_id=str(ok_id),
            reference_id="REF",
            reference_version=1,
            max_possible_score=5.0,
            suggested_score=4.0,
            step_evaluations=[],
            overall_feedback="Ổn",
        ),
        TimeoutError("LLM timed out"),
    ]
    publisher_mock = AsyncMock()
    handler = EssayGradingHandler(
        pipeline=pipeline_mock, event_publisher=publisher_mock
    )

    await handler.handle_submission_batch(job)

    assert (
        pipeline_mock.grade_submission_batch.call_args.kwargs["return_exceptions"]
        is True
    )
    routing_key, event = publisher_mock.publish.call_args.args
    assert routing_key == SUBMISSION_GRADING_COMPLETED_ROUTING_KEY
    assert [q.question_id for q in event.graded_questions] == [ok_id]
    assert len(event.failed_questions) == 1
    assert event.failed_questions[0].question_id == failed_id
    assert event.failed_questions[0].error_code == "TimeoutError"
    assert event.total_score == 4.0
    assert event.total_max_score == 5.0
    # The publisher sends submission events snake_case (by_alias=False), as the backend DTO expects.
    payload = json.loads(event.model_dump_json(by_alias=False))
    assert payload["failed_questions"][0]["question_id"] == str(failed_id)


@pytest.mark.asyncio
async def test_submission_batch_raises_when_every_question_fails():
    job, _, _ = _two_question_submission_job()
    pipeline_mock = AsyncMock()
    pipeline_mock.grade_submission_batch.return_value = [
        TimeoutError("first"),
        RuntimeError("second"),
    ]
    publisher_mock = AsyncMock()
    handler = EssayGradingHandler(
        pipeline=pipeline_mock, event_publisher=publisher_mock
    )

    with pytest.raises(TimeoutError, match="first"):
        await handler.handle_submission_batch(job)
    publisher_mock.publish.assert_not_awaited()


def _rubric_batch_job(count: int):
    from uuid import uuid4

    from app.schemas.essay_grading import (
        BatchRubricGenerationRequested,
        BatchRubricQuestionItem,
    )

    ids = [str(uuid4()) for _ in range(count)]
    job = BatchRubricGenerationRequested(
        batch_job_id=str(uuid4()),
        questions=[
            BatchRubricQuestionItem(
                question_id=qid, question_content=f"Câu {i}", max_score=5.0
            )
            for i, qid in enumerate(ids)
        ],
    )
    return job, ids


@pytest.mark.asyncio
async def test_batch_rubric_keeps_generated_rubrics_when_one_question_fails():
    from unittest.mock import MagicMock

    from app.schemas.essay_grading import RUBRIC_BATCH_GENERATION_COMPLETED_ROUTING_KEY

    job, (ok_id, failed_id) = _rubric_batch_job(2)
    good = MagicMock()
    good.model_dump.return_value = {"questionId": ok_id, "rubricId": "r1"}
    generator = AsyncMock()
    generator.generate_rubrics_batch.return_value = [
        good,
        TimeoutError("LLM timed out"),
    ]
    publisher = AsyncMock()
    handler = EssayGradingHandler(
        pipeline=AsyncMock(), event_publisher=publisher, rubric_generator=generator
    )

    await handler.handle_batch_rubric_generation(job)

    assert (
        generator.generate_rubrics_batch.call_args.kwargs["return_exceptions"] is True
    )
    routing_key, event = publisher.publish.call_args.args
    assert routing_key == RUBRIC_BATCH_GENERATION_COMPLETED_ROUTING_KEY
    payload = json.loads(event.model_dump_json(by_alias=True))
    assert payload["totalCount"] == 2
    assert payload["successCount"] == 1
    assert [r["questionId"] for r in payload["rubrics"]] == [ok_id]
    assert payload["failedQuestions"] == [
        {
            "questionId": failed_id,
            "errorCode": "TimeoutError",
            "errorMessage": "LLM timed out",
        }
    ]


@pytest.mark.asyncio
async def test_batch_rubric_raises_when_every_question_fails():
    job, _ = _rubric_batch_job(2)
    generator = AsyncMock()
    generator.generate_rubrics_batch.return_value = [
        RuntimeError("a"),
        RuntimeError("b"),
    ]
    publisher = AsyncMock()
    handler = EssayGradingHandler(
        pipeline=AsyncMock(), event_publisher=publisher, rubric_generator=generator
    )

    with pytest.raises(RuntimeError, match="a"):
        await handler.handle_batch_rubric_generation(job)
    publisher.publish.assert_not_awaited()


@pytest.mark.asyncio
async def test_generator_batch_isolates_failing_question_only_when_asked():
    from unittest.mock import MagicMock

    from app.services.essay_grading.rubric_generator import RubricGeneratorService

    generator = RubricGeneratorService.__new__(RubricGeneratorService)
    made = MagicMock()
    made.model_dump.return_value = {}

    async def fake(idx, item):
        if item["question_id"] == "bad":
            raise ValueError("bad rubric")
        return made

    generator._generate_batch_item = fake  # type: ignore[method-assign]
    items = [{"question_id": "bad"}, {"question_id": "ok"}]

    outcomes = await generator.generate_rubrics_batch(items, return_exceptions=True)
    assert isinstance(outcomes[0], ValueError)
    assert outcomes[1] is made

    with pytest.raises(ValueError):
        await generator.generate_rubrics_batch(items)
