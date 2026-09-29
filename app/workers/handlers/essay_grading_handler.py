"""RabbitMQ Message Handler for Essay Grading Jobs."""

import logging
from typing import Any
from uuid import UUID, uuid4

from app.messaging.publisher import MessagePublisher
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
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
from app.services.essay_grading.rubric_generator import RubricGeneratorService
from app.services.essay_grading.step_alignment_service import StepAlignmentService

logger = logging.getLogger(__name__)


class EssayGradingHandler:
    """Consumes EssayGradingRequested jobs, coordinates RAG retrieval and step grading."""

    def __init__(
        self,
        retrieval_service: HybridRetrievalService,
        step_alignment_service: StepAlignmentService,
        event_publisher: MessagePublisher,
        rubric_generator: RubricGeneratorService | None = None,
    ) -> None:
        self._retrieval_service = retrieval_service
        self._step_alignment_service = step_alignment_service
        self._event_publisher = event_publisher
        self._rubric_generator = rubric_generator

    async def handle(self, job: EssayGradingRequested) -> None:
        """Process an essay grading job end-to-end."""
        logger.info(
            "Processing essay grading job=%s submission=%s question=%s",
            job.job_id,
            job.submission_id,
            job.question_id,
        )

        student_steps = []
        if job.student_work and job.student_work.steps:
            student_steps = job.student_work.steps

        # Chuẩn bị thông tin Buổi học / Bài học
        lesson_title = None
        if job.lesson_context and job.lesson_context.lesson_title:
            lesson_title = job.lesson_context.lesson_title

        effective_topic = job.topic or lesson_title

        # BẬC 1: Ưu tiên tuyệt đối Barem do Giáo viên cung cấp / đã lưu trong Database Đề thi
        teacher_method = self._extract_teacher_solution_method(job.reference_method)

        if teacher_method and teacher_method.checkpoints:
            logger.info(
                "Using Teacher-provided rubric method=%s (%d checkpoints) for job=%s. Bypassing RAG.",
                teacher_method.method_id,
                len(teacher_method.checkpoints),
                job.job_id,
            )
            result = await self._step_alignment_service.evaluate_steps_tiered(
                raw_problem=job.question_text or "",
                student_steps=student_steps,
                reference_method=teacher_method,
                max_possible_score=job.max_possible_score,
                submission_id=job.submission_id,
                question_id=job.question_id,
            )
            result.lesson_context = job.lesson_context
        else:
            # BẬC 2: RAG Retrieval tìm Barem chuẩn trong PostgreSQL (pgvector) dựa vào lesson_context
            context_prefix = []
            if job.subject:
                context_prefix.append(f"Môn: {job.subject}")
            if job.grade:
                context_prefix.append(f"Lớp {job.grade}")
            if effective_topic:
                context_prefix.append(f"Bài học/Chuyên đề: {effective_topic}")

            prefix_str = " - ".join(context_prefix)
            raw_text = job.question_text or ""
            query_text = f"{prefix_str}. Đề bài: {raw_text}" if prefix_str else raw_text

            rubrics = await self._retrieval_service.retrieve_reference_rubrics(
                query_text=query_text,
                subject=job.subject,
                grade=job.grade,
                topic=effective_topic,
                top_k=1,
            )

            if rubrics:
                matched_rubric = rubrics[0]
                logger.info(
                    "Matched rubric %s (score=%.4f) for job=%s",
                    matched_rubric.chunk_id,
                    matched_rubric.final_score,
                    job.job_id,
                )

                method = SolutionMethod(
                    method_id=matched_rubric.payload.method_id or "M01",
                    method_name=matched_rubric.payload.method_name or "Chuẩn SGK",
                    checkpoints=matched_rubric.payload.checkpoints,
                )

                result = await self._step_alignment_service.evaluate_steps_tiered(
                    raw_problem=matched_rubric.payload.raw_problem,
                    student_steps=student_steps,
                    reference_method=method,
                    max_possible_score=job.max_possible_score,
                    submission_id=job.submission_id,
                    question_id=job.question_id,
                )

                result.is_auto_generated_rubric = True
                lesson_str = f"bài học '{lesson_title}'" if lesson_title else "SGK"
                result.warning_message = f"⚠️ Barem này được AI tự động lấy từ {lesson_str}. Thầy/Cô vui lòng duyệt lại trước khi chốt điểm."
                result.lesson_context = job.lesson_context
            elif self._rubric_generator:
                # BẬC 3: Fallback Rubric Synthesis qua LLM + RAG
                logger.info(
                    "No exact rubric found for job=%s. Generating dynamic rubric via LLM synthesis...",
                    job.job_id,
                )
                try:
                    generated = await self._rubric_generator.generate_rubric_for_question(
                        raw_problem=job.question_text or "",
                        question_id=job.question_id,
                        subject=job.subject or "Toán",
                        grade=job.grade or 10,
                        topic=effective_topic,
                        lesson_context=job.lesson_context,
                    )
                    result = await self._step_alignment_service.evaluate_steps_tiered(
                        raw_problem=generated.raw_problem,
                        student_steps=student_steps,
                        reference_method=generated.solution_method,
                        max_possible_score=job.max_possible_score,
                        submission_id=job.submission_id,
                        question_id=job.question_id,
                    )
                    result.is_auto_generated_rubric = True
                    lesson_str = f"bài học '{lesson_title}'" if lesson_title else "SGK"
                    result.warning_message = f"⚠️ Barem này được AI tự động tổng hợp từ tri thức {lesson_str}. Thầy/Cô vui lòng duyệt lại trước khi chốt điểm."
                    result.lesson_context = job.lesson_context
                except Exception as gen_err:
                    logger.warning("Failed dynamic rubric generation for job=%s: %s", job.job_id, gen_err)
                    result = self._build_no_rubric_fallback(job)
            else:
                logger.warning(
                    "No reference rubric found for job=%s. Flagging for mandatory teacher review",
                    job.job_id,
                )
                result = self._build_no_rubric_fallback(job)

        # Format Feedback text for Teacher/Student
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

        job_uuid = self._to_uuid(job.job_id)
        attempt_uuid = self._to_uuid(job.submission_id)
        question_uuid = self._to_uuid(job.question_id)

        completed_event = EssayGradingCompleted(
            job_id=job_uuid,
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
        logger.error("Terminal failure on essay grading job=%s: %s", getattr(job, "job_id", "unknown"), error)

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

    @staticmethod
    def _extract_teacher_solution_method(ref_method: Any) -> SolutionMethod | None:
        """Convert various reference_method shapes into a valid SolutionMethod DTO."""
        if not ref_method:
            return None

        if isinstance(ref_method, SolutionMethod):
            return ref_method

        if hasattr(ref_method, "checkpoints") and ref_method.checkpoints:
            return SolutionMethod(
                method_id=getattr(ref_method, "method_id", "M01"),
                method_name=getattr(ref_method, "method_name", "Barem Giáo viên"),
                checkpoints=ref_method.checkpoints,
            )

        if hasattr(ref_method, "key_steps") and ref_method.key_steps:
            checkpoints = [
                SemanticCheckpoint(
                    step_order=idx + 1,
                    name=getattr(ks, "description", f"Bước {idx + 1}"),
                    expected_outcome=getattr(ks, "description", f"Bước {idx + 1}"),
                    is_mandatory=True,
                )
                for idx, ks in enumerate(ref_method.key_steps)
            ]
            return SolutionMethod(
                method_id=getattr(ref_method, "method_id", "M01"),
                method_name=getattr(ref_method, "method_name", "Barem Giáo viên"),
                checkpoints=checkpoints,
            )

        if isinstance(ref_method, dict):
            raw_checkpoints = ref_method.get("checkpoints") or []
            if raw_checkpoints:
                parsed_cps = [
                    SemanticCheckpoint(**cp) if isinstance(cp, dict) else cp
                    for cp in raw_checkpoints
                ]
                return SolutionMethod(
                    method_id=ref_method.get("method_id", "M01"),
                    method_name=ref_method.get("method_name", "Barem Giáo viên"),
                    checkpoints=parsed_cps,
                )

        return None

    @staticmethod
    def _build_no_rubric_fallback(job: EssayGradingRequested) -> EssayGradingResult:
        """Construct a safe 0-score fallback when no rubric can be retrieved or generated."""
        return EssayGradingResult(
            submission_id=job.submission_id,
            question_id=job.question_id,
            reference_id="NO_REFERENCE_FALLBACK",
            reference_version=1,
            max_possible_score=job.max_possible_score,
            suggested_score=0.0,
            step_evaluations=[],
            review_status=ReviewRiskLevel.HIGH_RISK_MANDATORY_REVIEW,
            teacher_review_reasons=["Không tìm thấy barem chuẩn trong Knowledge Base"],
            is_auto_generated_rubric=True,
            warning_message="⚠️ Câu hỏi này chưa có Barem gốc và không tìm thấy bài tương đương trong SGK. Điểm gợi ý là 0.0, yêu cầu Giáo viên chấm tay.",
            lesson_context=job.lesson_context,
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
