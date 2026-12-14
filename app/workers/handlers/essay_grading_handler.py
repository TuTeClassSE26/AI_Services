"""RabbitMQ Message Handler for Essay Grading Jobs."""

import json
import logging
from typing import Any
from uuid import UUID, uuid5

from app.core.exceptions import PermanentJobError
from app.messaging.publisher import MessagePublisher
from app.pipelines.essay_grading_pipeline import EssayGradingInput, EssayGradingPipeline
from app.schemas.essay_grading import (
    ESSAY_GRADING_COMPLETED_ROUTING_KEY,
    ESSAY_GRADING_FAILED_ROUTING_KEY,
    RUBRIC_BATCH_GENERATION_COMPLETED_ROUTING_KEY,
    RUBRIC_BATCH_GENERATION_FAILED_ROUTING_KEY,
    SUBMISSION_GRADING_COMPLETED_ROUTING_KEY,
    SUBMISSION_GRADING_FAILED_ROUTING_KEY,
    BatchRubricGenerationCompleted,
    BatchRubricGenerationFailed,
    BatchRubricGenerationRequested,
    EssayGradingCompleted,
    EssayGradingFailed,
    EssayGradingRequested,
    EssayGradingResult,
    QuestionGradingDetail,
    QuestionGradingFailure,
    SubmissionGradingCompleted,
    SubmissionGradingFailed,
    SubmissionGradingRequested,
)
from app.services.essay_grading.rubric_generator import RubricGeneratorService

logger = logging.getLogger(__name__)


class EssayGradingHandler:
    """Consumes EssayGradingRequested & BatchRubricGenerationRequested jobs."""

    def __init__(
        self,
        pipeline: EssayGradingPipeline,
        event_publisher: MessagePublisher,
        rubric_generator: RubricGeneratorService | None = None,
    ) -> None:
        self._pipeline = pipeline
        self._event_publisher = event_publisher
        self._rubric_generator = rubric_generator

    async def handle(self, job: EssayGradingRequested) -> None:
        """Process an essay grading job end-to-end via pipeline."""
        self._validate_ids(job, ("job_id", "submission_id", "question_id"))
        logger.info(
            "Essay grading started job_id=%s submission_id=%s question_id=%s",
            job.job_id,
            job.submission_id,
            job.question_id,
        )

        student_steps = []
        if job.student_work and job.student_work.steps:
            student_steps = job.student_work.steps

        grading_input = EssayGradingInput(
            submission_id=job.submission_id,
            question_id=job.question_id,
            raw_problem=job.question_text or "",
            student_steps=student_steps,
            max_possible_score=job.max_possible_score,
            reference_method=job.reference_method,
            lesson_context=job.lesson_context,
            subject=job.subject or "Toán",
            grade=job.grade,
            topic=job.topic,
        )

        result: EssayGradingResult = await self._pipeline.grade_single_question(
            grading_input
        )

        # Build & publish completion event
        job_uuid = self._to_uuid(job.job_id)
        attempt_uuid = self._to_uuid(job.submission_id)
        question_uuid = self._to_uuid(job.question_id)

        step_breakdown = [
            {
                "step_index": se.step_index,
                "step_name": se.step_name,
                "status": se.status.value,
                "deduction": se.deduction,
                "awarded_score": se.awarded_score,
                "max_score": se.max_score,
                "matched_key_step_id": se.matched_key_step_id,
                "matched_method_id": se.matched_method_id,
                "feedback": se.feedback,
            }
            for se in result.step_evaluations
        ]

        completed_event = EssayGradingCompleted(
            event_id=uuid5(
                self._to_uuid(job.job_id), ESSAY_GRADING_COMPLETED_ROUTING_KEY
            ),
            job_id=job_uuid,
            attempt_id=attempt_uuid,
            question_id=question_uuid,
            score=result.suggested_score,
            feedback=result.overall_feedback
            or result.warning_message
            or "Đã hoàn thành chấm tự luận",
            rubric_breakdown=json.dumps(step_breakdown, ensure_ascii=False),
            step_alignment_details=json.dumps(
                result.model_dump(mode="json"), ensure_ascii=False
            ),
        )

        await self._event_publisher.publish(
            ESSAY_GRADING_COMPLETED_ROUTING_KEY,
            completed_event,
        )
        logger.info(
            "Grading completed job_id=%s submission_id=%s",
            job.job_id,
            job.submission_id,
        )

    async def handle_submission_batch(self, job: SubmissionGradingRequested) -> None:
        """Process an entire student submission (all N questions) in parallel via asyncio.gather."""
        self._validate_ids(job, ("job_id", "submission_id"))
        for question in job.questions:
            self._validate_ids(question, ("question_id",))
        logger.info(
            "Processing full submission batch job=%s submission=%s (total %d questions)",
            job.job_id,
            job.submission_id,
            len(job.questions),
        )

        grading_inputs = [
            EssayGradingInput(
                submission_id=job.submission_id,
                question_id=q.question_id,
                raw_problem=q.question_text or "",
                student_steps=(
                    q.student_work.steps
                    if q.student_work and q.student_work.steps
                    else []
                ),
                max_possible_score=q.max_possible_score,
                reference_method=q.reference_method,
                lesson_context=job.lesson_context,
                subject=job.subject or "Toán",
                grade=job.grade,
                topic=job.topic,
            )
            for q in job.questions
        ]

        # Execute all questions in parallel; one failing question must not discard the others.
        outcomes = await self._pipeline.grade_submission_batch(
            grading_inputs, return_exceptions=True
        )

        failures = [
            (q_input, outcome)
            for q_input, outcome in zip(job.questions, outcomes, strict=False)
            if isinstance(outcome, Exception)
        ]
        if failures and len(failures) == len(outcomes):
            # Nothing was graded: fail the job so the normal retry / terminal-failure path runs.
            raise failures[0][1]

        graded_details: list[QuestionGradingDetail] = []
        failed_details: list[QuestionGradingFailure] = []
        total_score = 0.0
        total_max_score = 0.0

        for q_input, failure in failures:
            logger.warning(
                "Question grading failed job_id=%s submission_id=%s question_id=%s: %s",
                job.job_id,
                job.submission_id,
                q_input.question_id,
                failure,
                exc_info=failure,
            )
            failed_details.append(
                QuestionGradingFailure(
                    question_id=self._to_uuid(q_input.question_id),
                    error_code=type(failure).__name__,
                    error_message=str(failure) or "Question grading failed",
                )
            )

        for q_input, res in zip(job.questions, outcomes, strict=False):
            if isinstance(res, Exception):
                continue
            step_breakdown = [
                {
                    "step_index": se.step_index,
                    "step_name": se.step_name,
                    "status": se.status.value,
                    "deduction": se.deduction,
                    "awarded_score": se.awarded_score,
                    "max_score": se.max_score,
                    "matched_key_step_id": se.matched_key_step_id,
                    "matched_method_id": se.matched_method_id,
                    "feedback": se.feedback,
                }
                for se in res.step_evaluations
            ]
            step_evals_json = [
                se.model_dump(mode="json") for se in res.step_evaluations
            ]
            q_detail = QuestionGradingDetail(
                question_id=self._to_uuid(q_input.question_id),
                score=res.suggested_score,
                suggested_score=res.suggested_score,
                max_possible_score=q_input.max_possible_score,
                max_score=q_input.max_possible_score,
                feedback=res.overall_feedback or res.warning_message or "Đã hoàn thành",
                rubric_breakdown=json.dumps(step_breakdown, ensure_ascii=False),
                step_alignment_details=json.dumps(
                    res.model_dump(mode="json"), ensure_ascii=False
                ),
                review_status=(
                    res.review_status.value
                    if hasattr(res.review_status, "value")
                    else str(res.review_status)
                ),
                teacher_review_reasons=res.teacher_review_reasons or [],
                step_evaluations=step_evals_json,
            )
            graded_details.append(q_detail)
            total_score += res.suggested_score
            total_max_score += q_input.max_possible_score

        completed_event = SubmissionGradingCompleted(
            event_id=uuid5(
                self._to_uuid(job.job_id), SUBMISSION_GRADING_COMPLETED_ROUTING_KEY
            ),
            job_id=self._to_uuid(job.job_id),
            submission_id=self._to_uuid(job.submission_id),
            student_id=job.student_id,
            total_score=round(total_score, 2),
            total_max_score=round(total_max_score, 2),
            graded_questions=graded_details,
            failed_questions=failed_details,
            overall_feedback=f"Hoàn thành chấm bài nộp: {round(total_score, 2)}/{round(total_max_score, 2)} điểm.",
        )

        await self._event_publisher.publish(
            SUBMISSION_GRADING_COMPLETED_ROUTING_KEY,
            completed_event,
        )
        logger.info(
            "Grading completed job_id=%s submission_id=%s",
            job.job_id,
            job.submission_id,
        )

    async def handle_batch_rubric_generation(
        self,
        job: BatchRubricGenerationRequested,
    ) -> None:
        """Process a batch rubric generation job from RabbitMQ."""
        self._validate_ids(job, ("batch_job_id",))
        for field in ("job_id", "assignment_id"):
            if getattr(job, field) is not None:
                self._to_uuid(getattr(job, field))
        for question in job.questions:
            self._validate_ids(question, ("question_id",))
        logger.info(
            "Processing RabbitMQ batch rubric generation job=%s (total %d questions)",
            job.batch_job_id,
            len(job.questions),
        )

        if self._rubric_generator is None:
            raise PermanentJobError(
                "Rubric generator must be injected by the composition root"
            )

        batch_items = [
            {
                "raw_problem": q.question_content,
                "question_id": q.question_id,
                "subject": q.subject or job.subject,
                "grade": q.grade_level or job.grade_level,
                "topic": q.chapter_title or q.lesson_title or job.topic,
                "lesson_context": q.session_info
                or ({"lesson_title": q.lesson_title} if q.lesson_title else None)
                or job.lesson_context,
                "max_score": q.max_score,
                "teacher_feedback": q.teacher_feedback,
                "current_rubric": q.current_rubric,
                "raw_solution": q.raw_solution or q.existing_solution_key,
                "owner_teacher_id": job.owner_teacher_id,
                "total_score": job.total_score,
            }
            for q in job.questions
        ]
        outcomes = await self._rubric_generator.generate_rubrics_batch(
            batch_items, return_exceptions=True
        )
        failures = [
            (question, outcome)
            for question, outcome in zip(job.questions, outcomes, strict=False)
            if isinstance(outcome, Exception)
        ]
        if failures and len(failures) == len(outcomes):
            # Nothing was generated: fail the job so the normal retry / terminal-failure path runs.
            raise failures[0][1]
        rubrics_output = [
            r.model_dump(mode="json", by_alias=True)
            for r in outcomes
            if not isinstance(r, Exception)
        ]
        failed_questions = [
            {
                # camelCase like the rest of this event (published by_alias).
                "questionId": str(question.question_id),
                "errorCode": type(error).__name__,
                "errorMessage": str(error) or "Rubric generation failed",
            }
            for question, error in failures
        ]

        logger.info(
            "Rubrics generated batch_job_id=%s count=%s",
            job.batch_job_id,
            len(rubrics_output),
        )

        batch_uuid = self._to_uuid(job.batch_job_id)
        job_uuid = self._to_uuid(job.job_id) if job.job_id else None
        assignment_uuid = (
            self._to_uuid(job.assignment_id) if job.assignment_id else None
        )

        completed_event = BatchRubricGenerationCompleted(
            event_id=uuid5(
                self._to_uuid(job.batch_job_id),
                RUBRIC_BATCH_GENERATION_COMPLETED_ROUTING_KEY,
            ),
            batch_job_id=batch_uuid,
            job_id=job_uuid,
            assignment_id=assignment_uuid,
            status="COMPLETED",
            total_count=len(job.questions),
            success_count=len(rubrics_output),
            rubrics=rubrics_output,
            failed_questions=failed_questions,
        )

        await self._event_publisher.publish(
            RUBRIC_BATCH_GENERATION_COMPLETED_ROUTING_KEY,
            completed_event,
        )
        logger.info(
            "Published BatchRubricGenerationCompleted for batch_job_id=%s (%d rubrics)",
            job.batch_job_id,
            len(rubrics_output),
        )

    async def handle_terminal_failure(
        self,
        job: EssayGradingRequested,
        error: Exception,
    ) -> None:
        """Handle fatal unrecoverable errors by notifying the caller."""
        logger.error(
            "Terminal failure on essay grading job=%s: %s",
            getattr(job, "job_id", "unknown"),
            error,
        )

        job_uuid = self._to_uuid(getattr(job, "job_id", None))
        attempt_uuid = self._to_uuid(getattr(job, "submission_id", None))
        question_uuid = self._to_uuid(getattr(job, "question_id", None))

        failed_event = EssayGradingFailed(
            event_id=uuid5(self._to_uuid(job.job_id), ESSAY_GRADING_FAILED_ROUTING_KEY),
            job_id=job_uuid,
            correlation_id=getattr(job, "correlation_id", None),
            attempt_id=attempt_uuid,
            question_id=question_uuid,
            error_code=type(error).__name__,
            error_message=str(error) or "Essay grading failed",
        )
        await self._event_publisher.publish(
            ESSAY_GRADING_FAILED_ROUTING_KEY,
            failed_event,
        )

    async def handle_batch_terminal_failure(
        self,
        job: BatchRubricGenerationRequested,
        error: Exception,
    ) -> None:
        """Handle fatal unrecoverable errors for batch rubric generation."""
        logger.error(
            "Terminal failure on batch rubric generation batch_job_id=%s: %s",
            getattr(job, "batch_job_id", "unknown"),
            error,
        )

        batch_uuid = self._to_uuid(getattr(job, "batch_job_id", None))
        job_uuid = (
            self._to_uuid(getattr(job, "job_id", None))
            if getattr(job, "job_id", None)
            else None
        )
        assignment_uuid = (
            self._to_uuid(getattr(job, "assignment_id", None))
            if getattr(job, "assignment_id", None)
            else None
        )

        failed_event = BatchRubricGenerationFailed(
            batch_job_id=batch_uuid,
            job_id=job_uuid,
            assignment_id=assignment_uuid,
            status="FAILED",
            error_code=type(error).__name__,
            error_message=str(error) or "Batch rubric generation failed",
        )
        await self._event_publisher.publish(
            RUBRIC_BATCH_GENERATION_FAILED_ROUTING_KEY,
            failed_event,
        )

    async def handle_submission_batch_terminal_failure(
        self,
        job: SubmissionGradingRequested,
        error: Exception,
    ) -> None:
        """Handle fatal unrecoverable errors for full submission batch grading."""
        logger.error(
            "Terminal failure on submission batch grading job=%s submission=%s: %s",
            getattr(job, "job_id", "unknown"),
            getattr(job, "submission_id", "unknown"),
            error,
        )

        job_uuid = self._to_uuid(getattr(job, "job_id", None))
        submission_uuid = self._to_uuid(getattr(job, "submission_id", None))

        failed_event = SubmissionGradingFailed(
            event_id=uuid5(
                self._to_uuid(job.job_id), SUBMISSION_GRADING_FAILED_ROUTING_KEY
            ),
            job_id=job_uuid,
            submission_id=submission_uuid,
            student_id=getattr(job, "student_id", None),
            error_code=type(error).__name__,
            error_message=str(error) or "Submission batch grading failed",
        )
        await self._event_publisher.publish(
            SUBMISSION_GRADING_FAILED_ROUTING_KEY,
            failed_event,
        )

    @classmethod
    def _validate_ids(cls, job: Any, fields: tuple[str, ...]) -> None:
        for field in fields:
            try:
                cls._to_uuid(getattr(job, field, None))
            except PermanentJobError as error:
                raise PermanentJobError(
                    f"Invalid {field}: {getattr(job, field, None)!r}"
                ) from error

    @staticmethod
    def _to_uuid(val: Any) -> UUID:
        """Reject missing, malformed and empty entity/request identities."""
        try:
            parsed = val if isinstance(val, UUID) else UUID(str(val))
        except (ValueError, TypeError, AttributeError) as error:
            raise PermanentJobError(f"Invalid UUID: {val!r}") from error
        if parsed.int == 0:
            raise PermanentJobError("Empty UUID is not a valid identity")
        return parsed
