"""RabbitMQ Message Handler for Essay Grading Jobs."""

import logging
from typing import Any
from uuid import UUID, uuid4

from app.messaging.publisher import MessagePublisher
from app.schemas.chunk import SolutionMethod
from app.schemas.essay_grading import (
    ESSAY_GRADING_COMPLETED_ROUTING_KEY,
    ESSAY_GRADING_FAILED_ROUTING_KEY,
    EssayGradingCompleted,
    EssayGradingFailed,
    EssayGradingRequested,
    EssayGradingResult,
    ReviewRiskLevel,
)
from app.services.essay_grading.retrieval_service import HybridRetrievalService
from app.services.essay_grading.step_alignment_service import StepAlignmentService

logger = logging.getLogger(__name__)


class EssayGradingHandler:
    """Consumes EssayGradingRequested jobs, coordinates RAG retrieval and step grading."""

    def __init__(
        self,
        retrieval_service: HybridRetrievalService,
        step_alignment_service: StepAlignmentService,
        event_publisher: MessagePublisher,
    ) -> None:
        self._retrieval_service = retrieval_service
        self._step_alignment_service = step_alignment_service
        self._event_publisher = event_publisher

    async def handle(self, job: EssayGradingRequested) -> None:
        """Process an essay grading job end-to-end."""
        logger.info(
            "Processing essay grading job=%s submission=%s question=%s",
            job.job_id,
            job.submission_id,
            job.question_id,
        )

        query_text = job.question_text or f"Môn {job.subject} Lớp {job.grade} {job.topic or ''}"
        
        # 1. RAG Retrieval tìm Barem phù hợp trong PostgreSQL (pgvector)
        rubrics = await self._retrieval_service.retrieve_reference_rubrics(
            query_text=query_text,
            subject=job.subject,
            grade=job.grade,
            topic=job.topic,
            top_k=1,
        )

        if not rubrics:
            logger.warning(
                "No reference rubric found for job=%s. Flagging for mandatory teacher review",
                job.job_id,
            )
            # Fallback nếu chưa có barem trong DB
            result = EssayGradingResult(
                submission_id=job.submission_id,
                question_id=job.question_id,
                reference_id="NO_REFERENCE_FALLBACK",
                reference_version=1,
                max_possible_score=job.max_possible_score,
                suggested_score=0.0,
                step_evaluations=[],
                review_status=ReviewRiskLevel.HIGH_RISK_MANDATORY_REVIEW,
                teacher_review_reasons=["Không tìm thấy barem chuẩn trong Knowledge Base"],
            )
        else:
            matched_rubric = rubrics[0]
            logger.info(
                "Matched rubric %s (score=%.4f) for job=%s",
                matched_rubric.chunk_id,
                matched_rubric.final_score,
                job.job_id,
            )

            # 2. Xây dựng SolutionMethod DTO
            method = SolutionMethod(
                method_id=matched_rubric.payload.method_id or "M01",
                method_name=matched_rubric.payload.method_name or "Chuẩn",
                checkpoints=matched_rubric.payload.checkpoints,
            )

            # 3. Dynamic Scaling & Step Alignment (2-Tier Cascading Engine)
            result = await self._step_alignment_service.evaluate_steps_tiered(
                raw_problem=matched_rubric.payload.raw_problem,
                student_steps=job.student_work.steps,
                reference_method=method,
                max_possible_score=job.max_possible_score,
                submission_id=job.submission_id,
                question_id=job.question_id,
            )

        # 4. Format Feedback text for Teacher/Student
        step_feedbacks = [
            f"Bước {s.step_index}: {s.feedback}"
            for s in result.step_evaluations
            if s.feedback
        ]
        combined_feedback = (
            "\n".join(step_feedbacks)
            if step_feedbacks
            else f"Điểm đề xuất: {result.suggested_score}/{result.max_possible_score}"
        )

        def _to_uuid(val: Any) -> UUID:
            if isinstance(val, UUID):
                return val
            try:
                return UUID(str(val))
            except Exception:
                return uuid4()

        attempt_uuid = _to_uuid(job.submission_id)
        question_uuid = _to_uuid(job.question_id)

        completed_event = EssayGradingCompleted(
            job_id=job.job_id,
            correlation_id=job.correlation_id,
            attempt_id=attempt_uuid,
            question_id=question_uuid,
            score=result.suggested_score,
            feedback=combined_feedback,
            rubric_breakdown=result.model_dump_json(by_alias=True),
            step_alignment_details=result.model_dump_json(by_alias=True),
            result=result,
        )
        await self._event_publisher.publish(
            ESSAY_GRADING_COMPLETED_ROUTING_KEY,
            completed_event,
        )
        logger.info(
            "Completed essay grading job=%s score=%.2f/%.2f risk=%s",
            job.job_id,
            result.suggested_score,
            result.max_possible_score,
            result.review_status.value,
        )

    async def handle_terminal_failure(
        self,
        job: EssayGradingRequested,
        error: Exception,
    ) -> None:
        """Handle fatal unrecoverable errors by notifying the caller."""
        logger.error("Terminal failure on essay grading job=%s: %s", job.job_id, error)

        def _to_uuid(val: Any) -> UUID:
            if isinstance(val, UUID):
                return val
            try:
                return UUID(str(val))
            except Exception:
                return uuid4()

        attempt_uuid = _to_uuid(job.submission_id)
        question_uuid = _to_uuid(job.question_id)

        failed_event = EssayGradingFailed(
            job_id=job.job_id,
            correlation_id=job.correlation_id,
            attempt_id=attempt_uuid,
            question_id=question_uuid,
            error_code=type(error).__name__,
            error_message=str(error) or "Essay grading failed",
        )
        await self._event_publisher.publish(
            ESSAY_GRADING_FAILED_ROUTING_KEY,
            failed_event,
        )
