"""Verify bytes sent to backend consumers, not just handler arguments."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from app.core.exceptions import PermanentJobError
from app.messaging.publisher import MessagePublisher
from app.schemas.essay_grading import (
    BatchRubricGenerationCompleted,
    BatchRubricGenerationFailed,
    EssayGradingCompleted,
    EssayGradingFailed,
    LessonContext,
    QuestionGradingDetail,
    SubmissionGradingCompleted,
    SubmissionGradingFailed,
)
from app.services.essay_grading.rubric_generator import RubricGeneratorService
from app.workers.handlers.essay_grading_handler import EssayGradingHandler


@pytest.mark.asyncio
async def test_publisher_preserves_each_receiver_contract():
    uid = uuid4()
    exchange = SimpleNamespace(publish=AsyncMock())
    connection = SimpleNamespace(
        channel=SimpleNamespace(get_exchange=AsyncMock(return_value=exchange))
    )
    publisher = MessagePublisher(connection, "events")
    detail = QuestionGradingDetail(
        question_id=uid,
        score=0,
        suggested_score=0,
        max_possible_score=10,
        max_score=10,
        review_status="HIGH_RISK_MANDATORY_REVIEW",
        teacher_review_reasons=["Check"],
        step_evaluations=[{"stepIndex": 1, "matchedKeyStepId": "step-1"}],
        step_alignment_details='{"reviewStatus":"HIGH_RISK_MANDATORY_REVIEW"}',
    )
    cases = [
        (
            "submission.grading.completed.v1",
            SubmissionGradingCompleted(submission_id=uid, graded_questions=[detail]),
            "event_id",
        ),
        (
            "submission.grading.failed.v1",
            SubmissionGradingFailed(
                submission_id=uid, error_code="ERROR", error_message="Failed"
            ),
            "event_id",
        ),
        (
            "rubric.generate.batch.failed",
            BatchRubricGenerationFailed(
                batch_job_id=uid, error_code="ERROR", error_message="Failed"
            ),
            "batch_job_id",
        ),
        (
            "rubric.generate.batch.completed",
            BatchRubricGenerationCompleted(
                batch_job_id=uid, total_count=1, success_count=1
            ),
            "batchJobId",
        ),
        (
            "essay.grading.completed.v1",
            EssayGradingCompleted(attempt_id=uid, question_id=uid),
            "eventId",
        ),
        (
            "essay.grading.failed.v1",
            EssayGradingFailed(
                attempt_id=uid,
                question_id=uid,
                error_code="ERROR",
                error_message="Failed",
            ),
            "eventId",
        ),
    ]
    for key, event, expected in cases:
        await publisher.publish(key, event)
        payload = json.loads(exchange.publish.call_args.args[0].body)
        assert expected in payload
        if key == "submission.grading.completed.v1":
            item = payload["graded_questions"][0]
            assert item["score"] == item["suggested_score"] == 0
            assert item["max_possible_score"] == item["max_score"] == 10
            assert item["review_status"] == "HIGH_RISK_MANDATORY_REVIEW"
            assert item["teacher_review_reasons"] == ["Check"]
            assert item["step_evaluations"][0]["stepIndex"] == 1
            assert (
                json.loads(item["step_alignment_details"])["reviewStatus"]
                == "HIGH_RISK_MANDATORY_REVIEW"
            )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "context",
    [
        LessonContext(subject="Physics", grade=12),
        {"subject": "Physics", "gradeLevel": 12},
    ],
)
async def test_session_context_without_title_reaches_retrieval(context):
    retrieval = Mock()
    retrieval.retrieve_reference_rubrics = AsyncMock(
        side_effect=RuntimeError("stop after retrieval")
    )
    generator = RubricGeneratorService(retrieval_service=retrieval, llm_client=Mock())
    with pytest.raises(RuntimeError):
        await generator.generate_rubric_for_question(
            raw_problem="test", lesson_context=context
        )
    assert retrieval.retrieve_reference_rubrics.call_args.kwargs["subject"] == "Physics"
    assert retrieval.retrieve_reference_rubrics.call_args.kwargs["grade"] == 12
    with pytest.raises(RuntimeError):
        await generator.generate_rubric_for_question(
            raw_problem="test", lesson_context=context, subject="Chemistry", grade=11
        )
    assert (
        retrieval.retrieve_reference_rubrics.call_args.kwargs["subject"] == "Chemistry"
    )
    assert retrieval.retrieve_reference_rubrics.call_args.kwargs["grade"] == 11


@pytest.mark.asyncio
async def test_batch_forwards_refinement():
    generator = RubricGeneratorService(retrieval_service=Mock(), llm_client=Mock())
    result = Mock()
    result.model_dump.return_value = {}
    generator.generate_rubric_for_question = AsyncMock(return_value=result)
    rubric = {"coreConcept": "test"}
    await generator.generate_rubrics_batch(
        [
            {
                "raw_problem": "test",
                "current_rubric": rubric,
                "teacher_feedback": "refine",
                "existing_solution_key": "answer",
            }
        ]
    )
    args = generator.generate_rubric_for_question.call_args.kwargs
    assert args["current_rubric"] == rubric
    assert args["teacher_feedback"] == "refine"
    assert args["raw_solution"] == "answer"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_id", [None, "invalid", "00000000-0000-0000-0000-000000000000"]
)
async def test_invalid_id_rejected_before_grading(bad_id):
    pipeline = AsyncMock()
    publisher = AsyncMock()
    handler = EssayGradingHandler(pipeline, publisher)
    job = SimpleNamespace(job_id=uuid4(), submission_id=bad_id, question_id=uuid4())
    with pytest.raises(PermanentJobError, match="submission_id"):
        await handler.handle(job)
    pipeline.grade_single_question.assert_not_called()
    publisher.publish.assert_not_called()


@pytest.mark.asyncio
async def test_rabbitmq_batch_refinement_reaches_generator():
    from app.schemas.essay_grading import BatchRubricGenerationRequested

    generator = AsyncMock()
    generator.generate_rubrics_batch.return_value = []
    handler = EssayGradingHandler(AsyncMock(), AsyncMock(), generator)
    job = BatchRubricGenerationRequested.model_validate(
        {
            "batchJobId": str(uuid4()),
            "questions": [
                {
                    "questionId": str(uuid4()),
                    "questionContent": "test",
                    "currentRubric": {"coreConcept": "test"},
                    "teacherFeedback": "refine",
                    "existingSolutionKey": "answer",
                }
            ],
        }
    )
    await handler.handle_batch_rubric_generation(job)
    item = generator.generate_rubrics_batch.call_args.args[0][0]
    assert item["current_rubric"] == {"coreConcept": "test"}
    assert item["teacher_feedback"] == "refine"
    assert item["raw_solution"] == "answer"


@pytest.mark.parametrize("field", ["submission_id", "question_id"])
@pytest.mark.parametrize(
    "bad_id", ["invalid", "", "00000000-0000-0000-0000-000000000000"]
)
def test_http_grading_rejects_invalid_entity_ids(field, bad_id):
    from app.api.v1.essay_grading import SingleQuestionGradingRequest
    from pydantic import ValidationError

    payload = dict(
        submission_id=str(uuid4()), question_id=str(uuid4()), raw_problem="x"
    )
    payload[field] = bad_id
    with pytest.raises(ValidationError):
        SingleQuestionGradingRequest.model_validate(payload)


def test_http_submission_rejects_cross_submission_question():
    from app.api.v1.essay_grading import SubmissionBatchGradingRequest
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="enclosing submission"):
        SubmissionBatchGradingRequest.model_validate(
            {
                "submission_id": str(uuid4()),
                "questions": [
                    {
                        "submission_id": str(uuid4()),
                        "question_id": str(uuid4()),
                        "raw_problem": "x",
                    }
                ],
            }
        )


def test_http_teacher_rubric_preserves_camel_metadata_and_scores():
    from app.api.v1.essay_grading import SingleQuestionGradingRequest
    from app.services.essay_grading.step_alignment_service import StepAlignmentService

    request = SingleQuestionGradingRequest.model_validate(
        {
            "submissionId": "  " + str(uuid4()).upper() + "  ",
            "questionId": str(uuid4()),
            "rawProblem": "x",
            "maxScore": 10,
            "referenceMethod": {
                "methodId": "teacher",
                "methodName": "Custom",
                "isPrimary": True,
                "checkpoints": [
                    {
                        "stepOrder": 1,
                        "name": "A",
                        "expectedOutcome": "B",
                        "maxScore": 4,
                        "isMandatory": False,
                        "criteria": "partial credit",
                    },
                    {
                        "stepOrder": 2,
                        "name": "C",
                        "expectedOutcome": "D",
                        "maxScore": 6,
                    },
                ],
            },
        }
    )
    method = request.reference_method
    assert method.method_id == "teacher"
    assert method.method_name == "Custom"
    assert method.is_primary is True
    assert method.checkpoints[0].is_mandatory is False
    assert method.checkpoints[0].criteria == "partial credit"
    assert StepAlignmentService.calculate_step_max_scores(method.checkpoints, 10) == [
        4,
        6,
    ]
    assert request.submission_id == request.submission_id.strip().lower()


@pytest.mark.asyncio
@pytest.mark.parametrize("cap", [0, 0.25, 10])
async def test_batch_generation_preserves_explicit_cap(cap):
    generator = RubricGeneratorService(retrieval_service=Mock(), llm_client=Mock())
    result = Mock()
    result.model_dump.return_value = {}
    generator.generate_rubric_for_question = AsyncMock(return_value=result)
    await generator.generate_rubrics_batch([{"raw_problem": "x", "max_score": cap}])
    assert generator.generate_rubric_for_question.call_args.kwargs["max_score"] == cap


@pytest.mark.asyncio
async def test_replayed_submission_keeps_event_identity():
    from app.schemas.essay_grading import SubmissionGradingRequested

    job = SubmissionGradingRequested.model_validate(
        {
            "job_id": str(uuid4()),
            "submission_id": str(uuid4()),
            "questions": [
                {
                    "question_id": str(uuid4()),
                    "student_work": {
                        "submission_id": str(uuid4()),
                        "question_id": str(uuid4()),
                        "steps": [{"step_index": 1, "raw_text": "x"}],
                    },
                }
            ],
        }
    )
    pipeline = AsyncMock()
    pipeline.grade_submission_batch.return_value = []
    publisher = AsyncMock()
    handler = EssayGradingHandler(pipeline, publisher)
    await handler.handle_submission_batch(job)
    first = publisher.publish.call_args.args[1].event_id
    await handler.handle_submission_batch(job)
    assert publisher.publish.call_args.args[1].event_id == first
    await handler.handle_submission_batch_terminal_failure(job, RuntimeError("failed"))
    failed = publisher.publish.call_args.args[1].event_id
    assert failed != first
    await handler.handle_submission_batch_terminal_failure(
        job, RuntimeError("failed again")
    )
    assert publisher.publish.call_args.args[1].event_id == failed
