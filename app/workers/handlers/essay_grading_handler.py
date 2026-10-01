"""RabbitMQ Message Handler for Essay Grading Jobs."""

import json
import logging
from typing import Any
from uuid import UUID, uuid4

from app.messaging.publisher import MessagePublisher
from app.pipelines.essay_grading_pipeline import EssayGradingInput, EssayGradingPipeline
from app.services.essay_grading.rubric_generator import RubricGeneratorService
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
    SubmissionGradingCompleted,
    SubmissionGradingFailed,
    SubmissionGradingRequested,
)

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
        logger.info(
            "Processing essay grading job=%s submission=%s question=%s | reference_method incoming=%s",
            job.job_id,
            job.submission_id,
            job.question_id,
            job.reference_method,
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
            grade=job.grade or 10,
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
                "status": se.status.value,
                "deduction": se.deduction,
                "feedback": se.feedback,
            }
            for se in result.step_evaluations
        ]

        completed_event = EssayGradingCompleted(
            job_id=job_uuid,
            attempt_id=attempt_uuid,
            question_id=question_uuid,
            score=result.suggested_score,
            feedback=result.overall_feedback or result.warning_message or "Đã hoàn thành chấm tự luận",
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
            "Published EssayGradingCompleted for job=%s (submission=%s, question=%s):\nScore: %.2f/%.2f | Risk: %s\nEvent Output:\n%s",
            job.job_id,
            job.submission_id,
            job.question_id,
            result.suggested_score,
            result.max_possible_score,
            result.review_status.value,
            json.dumps(completed_event.model_dump(mode="json"), ensure_ascii=False, indent=2),
        )

    async def handle_submission_batch(self, job: SubmissionGradingRequested) -> None:
        """Process an entire student submission (all N questions) in parallel via asyncio.gather."""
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
                student_steps=q.student_work.steps if q.student_work and q.student_work.steps else [],
                max_possible_score=q.max_possible_score,
                reference_method=q.reference_method,
                lesson_context=job.lesson_context,
                subject=job.subject or "Toán",
                grade=job.grade or 10,
                topic=job.topic,
            )
            for q in job.questions
        ]

        # Execute all questions in parallel via Pipeline (Async Tasks)
        results: list[EssayGradingResult] = await self._pipeline.grade_submission_batch(grading_inputs)

        graded_details: list[QuestionGradingDetail] = []
        total_score = 0.0
        total_max_score = 0.0

        for q_input, res in zip(job.questions, results, strict=False):
            step_breakdown = [
                {
                    "step_index": se.step_index,
                    "status": se.status.value,
                    "deduction": se.deduction,
                    "feedback": se.feedback,
                }
                for se in res.step_evaluations
            ]
            q_detail = QuestionGradingDetail(
                question_id=self._to_uuid(q_input.question_id),
                score=res.suggested_score,
                max_possible_score=q_input.max_possible_score,
                feedback=res.overall_feedback or res.warning_message or "Đã hoàn thành",
                rubric_breakdown=json.dumps(step_breakdown, ensure_ascii=False),
                step_alignment_details=json.dumps(res.model_dump(mode="json"), ensure_ascii=False),
            )
            graded_details.append(q_detail)
            total_score += res.suggested_score
            total_max_score += q_input.max_possible_score

        completed_event = SubmissionGradingCompleted(
            job_id=self._to_uuid(job.job_id),
            submission_id=self._to_uuid(job.submission_id),
            student_id=job.student_id,
            total_score=round(total_score, 2),
            total_max_score=round(total_max_score, 2),
            graded_questions=graded_details,
            overall_feedback=f"Hoàn thành chấm bài nộp: {round(total_score, 2)}/{round(total_max_score, 2)} điểm.",
        )

        await self._event_publisher.publish(
            SUBMISSION_GRADING_COMPLETED_ROUTING_KEY,
            completed_event,
        )
        logger.info(
            "Published SubmissionGradingCompleted for submission=%s (Total score: %.2f/%.2f)",
            job.submission_id,
            completed_event.total_score,
            completed_event.total_max_score,
        )

    async def handle_batch_rubric_generation(
        self,
        job: BatchRubricGenerationRequested,
    ) -> None:
        """Process a batch rubric generation job from RabbitMQ."""
        logger.info(
            "Processing RabbitMQ batch rubric generation job=%s (total %d questions)",
            job.batch_job_id,
            len(job.questions),
        )

        if not self._rubric_generator:
            from app.clients.openai_client import OpenAIClient
            from app.core.config import get_settings
            from app.services.essay_grading.retrieval_service import HybridRetrievalService

            settings = get_settings()
            retrieval_service = HybridRetrievalService(settings=settings)
            llm_client = OpenAIClient(settings=settings)
            self._rubric_generator = RubricGeneratorService(
                retrieval_service=retrieval_service,
                llm_client=llm_client,
            )

        batch_items = [
            {
                "raw_problem": q.question_content,
                "question_id": q.question_id,
                "subject": q.subject or job.subject,
                "grade": q.grade_level or job.grade_level,
                "topic": q.chapter_title or q.lesson_title or job.topic,
                "lesson_context": q.session_info or ({"lesson_title": q.lesson_title} if q.lesson_title else None) or job.lesson_context,
                "max_score": q.max_score,
            }
            for q in job.questions
        ]
        res_list = await self._rubric_generator.generate_rubrics_batch(batch_items)
        rubrics_output = [r.model_dump(mode="json", by_alias=True) for r in res_list]

        logger.info(
            "Generated batch rubrics for batch_job_id=%s (%d questions):\n%s",
            job.batch_job_id,
            len(rubrics_output),
            json.dumps(rubrics_output, ensure_ascii=False, indent=2),
        )

        batch_uuid = self._to_uuid(job.batch_job_id)
        job_uuid = self._to_uuid(job.job_id) if job.job_id else None
        assignment_uuid = self._to_uuid(job.assignment_id) if job.assignment_id else None

        completed_event = BatchRubricGenerationCompleted(
            batch_job_id=batch_uuid,
            job_id=job_uuid,
            assignment_id=assignment_uuid,
            status="COMPLETED",
            total_count=len(job.questions),
            success_count=len(rubrics_output),
            rubrics=rubrics_output,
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
        job_uuid = self._to_uuid(getattr(job, "job_id", None)) if getattr(job, "job_id", None) else None
        assignment_uuid = self._to_uuid(getattr(job, "assignment_id", None)) if getattr(job, "assignment_id", None) else None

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

    @staticmethod
    def _to_uuid(val: Any) -> UUID:
        """Safely coerce any value to a UUID."""
        if isinstance(val, UUID):
            return val
        if not val:
            return uuid4()
        try:
            return UUID(str(val))
        except Exception:
            return uuid4()
