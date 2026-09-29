"""Step Alignment and Dynamic Score Scaling Service for STEM Essay Grading."""

import logging
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
from app.schemas.essay_grading import (
    EssayGradingResult,
    ExtractedStudentStep,
    ReviewRiskLevel,
    StepEvaluation,
    StepEvaluationStatus,
    VerifierType,
)
from app.services.essay_grading.llm_adjudicator import LLMAdjudicationResponse, LLMAdjudicator

logger = logging.getLogger(__name__)


class StepAlignmentService:
    """Service for aligning OCR student steps with rubrics and dynamic score scaling.

    Supports dual-mode evaluation:
    - Tier 1: Deterministic fast alignment (Rule-based / Exact Match)
    - Tier 2: LLM Adjudication (Deep pedagogical reasoning using provider-agnostic LLMClient)
    """

    def __init__(self, adjudicator: LLMAdjudicator | None = None) -> None:
        self._adjudicator = adjudicator

    @staticmethod
    def calculate_step_max_scores(
        checkpoints: list[SemanticCheckpoint],
        max_possible_score: float,
    ) -> list[float]:
        """Scale step max scores dynamically based on question max possible score."""
        if not checkpoints:
            return []

        total_steps = len(checkpoints)
        step_scores: list[float] = []

        has_custom_weights = any(cp.relative_weight is not None for cp in checkpoints)

        if has_custom_weights:
            for cp in checkpoints:
                weight = (
                    cp.relative_weight
                    if cp.relative_weight is not None
                    else (1.0 / total_steps)
                )
                step_scores.append(round(max_possible_score * weight, 2))
        else:
            equal_score = round(max_possible_score / total_steps, 2)
            step_scores = [equal_score] * total_steps

        diff = max_possible_score - sum(step_scores)
        if step_scores:
            step_scores[-1] = round(step_scores[-1] + diff, 2)

        return step_scores

    async def evaluate_steps_tiered(
        self,
        raw_problem: str,
        student_steps: list[ExtractedStudentStep],
        reference_method: SolutionMethod,
        max_possible_score: float,
        submission_id: str = "SUB_DEMO",
        question_id: str = "Q_DEMO",
    ) -> EssayGradingResult:
        """Always route essay grading to Tier 2 LLM Adjudicator for deep pedagogical and mathematical logic reasoning."""
        if self._adjudicator:
            logger.info(
                "Routing submission=%s question=%s directly to Tier 2 LLM Adjudicator for deep logic verification...",
                submission_id,
                question_id,
            )
            return await self.evaluate_steps_with_llm(
                raw_problem=raw_problem,
                student_steps=student_steps,
                reference_method=reference_method,
                max_possible_score=max_possible_score,
                submission_id=submission_id,
                question_id=question_id,
            )

        logger.warning("LLM Adjudicator not configured! Falling back to Tier 1 deterministic alignment.")
        return self.evaluate_steps(
            student_steps=student_steps,
            reference_method=reference_method,
            max_possible_score=max_possible_score,
            submission_id=submission_id,
            question_id=question_id,
        )

    async def evaluate_steps_with_llm(
        self,
        raw_problem: str,
        student_steps: list[ExtractedStudentStep],
        reference_method: SolutionMethod,
        max_possible_score: float,
        submission_id: str = "SUB_DEMO",
        question_id: str = "Q_DEMO",
    ) -> EssayGradingResult:
        """Deep evaluate student steps using LLM Adjudicator."""
        if not self._adjudicator:
            logger.warning("LLM Adjudicator is not configured, falling back to deterministic alignment")
            return self.evaluate_steps(
                student_steps=student_steps,
                reference_method=reference_method,
                max_possible_score=max_possible_score,
                submission_id=submission_id,
                question_id=question_id,
            )

        checkpoints = reference_method.checkpoints
        step_max_scores = self.calculate_step_max_scores(checkpoints, max_possible_score)

        # 1. Gọi LLM Adjudicator thẩm định
        llm_response: LLMAdjudicationResponse = await self._adjudicator.adjudicate(
            raw_problem=raw_problem,
            method=reference_method,
            student_steps=student_steps,
        )

        step_evaluations: list[StepEvaluation] = []
        earned_score = 0.0
        has_error = False

        # 2. Map decisions từ LLM sang StepEvaluation DTOs kèm Dynamic Score
        decision_map = {d.checkpoint_step_order: d for d in llm_response.decisions}

        for idx, cp in enumerate(checkpoints):
            step_score_cap = step_max_scores[idx] if idx < len(step_max_scores) else 0.0
            step_num = idx + 1
            decision = decision_map.get(cp.step_order)

            if not decision:
                step_evaluations.append(
                    StepEvaluation(
                        step_index=step_num,
                        matched_key_step_id=f"{reference_method.method_id}_STEP_{cp.step_order}",
                        status=StepEvaluationStatus.SKIPPED,
                        is_first_meaningful_error=(not has_error),
                        consequential_error=has_error,
                        deduction=step_score_cap,
                        feedback=f"Học sinh bỏ sót bước: {cp.name}",
                        verifier_type=VerifierType.LLM_ADJUDICATOR,
                        confidence=0.90,
                    )
                )
                has_error = True
                continue

            is_consequential = (
                decision.status == StepEvaluationStatus.CONSEQUENTIAL_ERROR
                or decision.consequential_error
            )

            if decision.status == StepEvaluationStatus.CORRECT:
                earned_score += step_score_cap
                deduction = 0.0
                is_first_error = False
                consequential = False
            elif is_consequential:
                # Lỗi dây chuyền: trừ 100% điểm bước này do đáp số/kết quả mốc này bị sai theo
                deduction = step_score_cap
                is_first_error = False
                consequential = True
                has_error = True
            else:
                deduction = step_score_cap
                is_first_error = not has_error
                consequential = False
                has_error = True

            step_evaluations.append(
                StepEvaluation(
                    step_index=step_num,
                    matched_key_step_id=f"{reference_method.method_id}_STEP_{cp.step_order}",
                    status=decision.status if not is_consequential else StepEvaluationStatus.CONSEQUENTIAL_ERROR,
                    is_first_meaningful_error=is_first_error,
                    consequential_error=consequential,
                    deduction=deduction,
                    feedback=decision.feedback if not is_consequential else f"{decision.feedback} (Lỗi dây chuyền do kết quả trước đó chưa đúng)",
                    evidence=decision.student_evidence,
                    verifier_type=VerifierType.LLM_ADJUDICATOR,
                    confidence=decision.confidence,
                )
            )

        is_alt_method = bool(getattr(llm_response, "is_valid_alternative_solution", False))
        if is_alt_method and not has_error:
            earned_score = max_possible_score

        earned_score = max(0.0, min(earned_score, max_possible_score))
        risk_level = (
            ReviewRiskLevel.LOW_RISK_READY_FOR_QUICK_APPROVAL
            if earned_score == max_possible_score
            else ReviewRiskLevel.MEDIUM_RISK_REVIEW_RECOMMENDED
        )

        review_reasons = []
        if is_alt_method:
            alt_desc = getattr(llm_response, "alternative_solution_explanation", None) or "Cách giải sáng tạo/khác Barem nhưng lập luận hoàn toàn đúng và chặt chẽ"
            review_reasons.append(f"💡 {alt_desc}")
        if has_error:
            review_reasons.append(llm_response.reasoning_summary)

        final_result = EssayGradingResult(
            submission_id=submission_id,
            question_id=question_id,
            reference_id=reference_method.method_id,
            reference_version=1,
            detected_method_id=reference_method.method_id,
            detected_method_name=reference_method.method_name,
            detected_alternative_method=is_alt_method,
            method_match_confidence=1.0 if (llm_response.overall_method_matched or is_alt_method) else 0.7,
            max_possible_score=max_possible_score,
            suggested_score=round(earned_score, 2),
            step_evaluations=step_evaluations,
            review_status=risk_level,
            teacher_review_reasons=review_reasons,
            tier1_fully_resolved=False,
            llm_adjudication_used=True,
            overall_feedback=llm_response.reasoning_summary,
        )

        # Print beautiful summary audit log
        logger.info("\n" + "=" * 20 + " [EVALUATION RESULT SUMMARY] " + "=" * 20)
        logger.info("📌 Submission ID : %s | Question ID: %s", submission_id, question_id)
        logger.info("🎯 Score         : %.2f / %.2f", final_result.suggested_score, max_possible_score)
        logger.info("📊 Risk Level    : %s", final_result.review_status.value)
        logger.info("📋 Step Details  :")
        for se in step_evaluations:
            status_icon = "✅" if se.status == StepEvaluationStatus.CORRECT else ("🔄" if se.consequential_error else "❌")
            logger.info(
                "   [%s Step %d] Status=%s | Deduction=%.2f | Feedback: %s",
                status_icon,
                se.step_index,
                se.status.value,
                se.deduction,
                se.feedback,
            )
        if llm_response.reasoning_summary:
            logger.info("💡 AI Summary    : %s", llm_response.reasoning_summary)
        logger.info("=" * 67)

        return final_result

    def evaluate_steps(
        self,
        student_steps: list[ExtractedStudentStep],
        reference_method: SolutionMethod,
        max_possible_score: float,
        submission_id: str = "SUB_DEMO",
        question_id: str = "Q_DEMO",
    ) -> EssayGradingResult:
        """Fast evaluate student steps using deterministic rule matching (Tier 1)."""
        checkpoints = reference_method.checkpoints
        step_max_scores = self.calculate_step_max_scores(checkpoints, max_possible_score)

        step_evaluations: list[StepEvaluation] = []
        earned_score = 0.0
        first_error_found = False

        for idx, cp in enumerate(checkpoints):
            step_score_cap = step_max_scores[idx] if idx < len(step_max_scores) else 0.0
            student_step = student_steps[idx] if idx < len(student_steps) else None

            if not student_step:
                step_evaluations.append(
                    StepEvaluation(
                        step_index=idx + 1,
                        matched_key_step_id=f"{reference_method.method_id}_STEP_{cp.step_order}",
                        status=StepEvaluationStatus.SKIPPED,
                        is_first_meaningful_error=(not first_error_found),
                        consequential_error=first_error_found,
                        deduction=step_score_cap,
                        feedback=f"Thiếu bước bắt buộc: {cp.name} ({cp.expected_outcome})",
                        verifier_type=VerifierType.DETERMINISTIC_ALGEBRA,
                        confidence=0.95,
                    )
                )
                first_error_found = True
                continue

            content = f"{student_step.raw_text} {student_step.latex_content or ''}".lower()
            content_clean = content.replace(" ", "").replace(",", ".")

            expected_clean = cp.expected_outcome.replace("$", "").lower()
            # Trích xuất các số hoặc biểu thức mấu chốt sau dấu =
            expected_parts = [p.strip().replace(" ", "").replace(",", ".") for p in expected_clean.split("=") if p.strip()]
            final_target = expected_parts[-1] if expected_parts else ""

            # Check xem giá trị kỳ vọng có xuất hiện trong bài làm của học sinh không
            is_correct = False
            if final_target and final_target in content_clean:
                is_correct = True
            elif any(part in content_clean for part in expected_parts if len(part) >= 2):
                is_correct = True

            if is_correct and not first_error_found:
                earned_score += step_score_cap
                step_evaluations.append(
                    StepEvaluation(
                        step_index=idx + 1,
                        matched_key_step_id=f"{reference_method.method_id}_STEP_{cp.step_order}",
                        status=StepEvaluationStatus.CORRECT,
                        is_first_meaningful_error=False,
                        consequential_error=False,
                        deduction=0.0,
                        feedback=f"Đạt mốc: {cp.name}",
                        verifier_type=VerifierType.DETERMINISTIC_ALGEBRA,
                        confidence=0.95,
                    )
                )
            elif not first_error_found:
                first_error_found = True
                step_evaluations.append(
                    StepEvaluation(
                        step_index=idx + 1,
                        matched_key_step_id=f"{reference_method.method_id}_STEP_{cp.step_order}",
                        status=StepEvaluationStatus.CALCULATION_ERROR,
                        is_first_meaningful_error=True,
                        consequential_error=False,
                        deduction=step_score_cap,
                        feedback=f"Sai kết quả tại mốc: {cp.name}. Kỳ vọng: {cp.expected_outcome}",
                        verifier_type=VerifierType.DETERMINISTIC_ALGEBRA,
                        confidence=0.90,
                    )
                )
            else:
                step_evaluations.append(
                    StepEvaluation(
                        step_index=idx + 1,
                        matched_key_step_id=f"{reference_method.method_id}_STEP_{cp.step_order}",
                        status=StepEvaluationStatus.CONSEQUENTIAL_ERROR,
                        is_first_meaningful_error=False,
                        consequential_error=True,
                        deduction=step_score_cap,
                        feedback=f"Sai dây chuyền do kết quả trước đó chưa đúng tại mốc: {cp.name}",
                        verifier_type=VerifierType.DETERMINISTIC_ALGEBRA,
                        confidence=0.85,
                    )
                )

        earned_score = max(0.0, min(earned_score, max_possible_score))
        risk_level = (
            ReviewRiskLevel.LOW_RISK_READY_FOR_QUICK_APPROVAL
            if earned_score == max_possible_score
            else ReviewRiskLevel.MEDIUM_RISK_REVIEW_RECOMMENDED
        )

        return EssayGradingResult(
            submission_id=submission_id,
            question_id=question_id,
            reference_id=reference_method.method_id,
            reference_version=1,
            detected_method_id=reference_method.method_id,
            detected_method_name=reference_method.method_name,
            method_match_confidence=0.95,
            max_possible_score=max_possible_score,
            suggested_score=round(earned_score, 2),
            step_evaluations=step_evaluations,
            review_status=risk_level,
            teacher_review_reasons=["Cần duyệt vì có bước sai"] if first_error_found else [],
            tier1_fully_resolved=True,
            llm_adjudication_used=False,
            overall_feedback="Hoàn thành xuất sắc toàn bộ các bước giải." if earned_score == max_possible_score else "Bài làm có bước bị sai hoặc thiếu, vui lòng kiểm tra lại chi tiết từng bước.",
        )
