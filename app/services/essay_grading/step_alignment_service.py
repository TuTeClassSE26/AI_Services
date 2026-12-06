"""Step Alignment and Dynamic Score Scaling Service for STEM Essay Grading."""

import logging
import re

from app.core.exceptions import GradingConfigurationError, GradingValidationError
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
from app.schemas.essay_grading import (
    MATH_ERROR_CODE_TO_CATEGORY,
    ErrorVerificationStatus,
    EssayGradingResult,
    ExtractedStudentStep,
    ReviewRiskLevel,
    StepError,
    StepEvaluation,
    StepEvaluationStatus,
    VerifierType,
)
from app.services.essay_grading.llm_adjudicator import (
    LLMAdjudicationResponse,
    LLMAdjudicator,
    LLMStepDecision,
)

logger = logging.getLogger(__name__)


def _sanitize_latex_text(text: str | None) -> str | None:
    """Repair common JSON escape damage in LLM feedback before logging/publishing."""
    if not text:
        return text

    text = text.replace("\r", "\\r")
    text = text.replace("\f", "\\f")
    text = text.replace("\b", "\\b")
    text = text.replace("\v", "\\v")
    text = re.sub(r"\t(ext|heta|an|imes|riangle|au)", r"\\t\1", text)
    text = re.sub(r"(?<!\\)\s+ext\{", r" \\text{", text)
    text = re.sub(r"(?<!\\)\bext\{", r"\\text{", text)
    text = re.sub(r"(?i)(vect[ơo]\s+)ar\{", r"\1\\vec{", text)
    text = re.sub(r"(?<!\\)\bar\{", r"\\bar{", text)
    text = re.sub(r"(?<!\\)\bvec\{", r"\\vec{", text)
    text = re.sub(r"(?<!\\)\boverrightarrow\{", r"\\overrightarrow{", text)
    text = re.sub(r"(?<!\\)\bfrac\{", r"\\frac{", text)
    text = re.sub(r"(?<!\\)\brightarrow\b", r"\\rightarrow", text)
    return text


_STATUSES_WITHOUT_TAXONOMY_ERRORS = frozenset(
    {
        StepEvaluationStatus.CORRECT,
        StepEvaluationStatus.CONSEQUENTIAL_ERROR,
        StepEvaluationStatus.SKIPPED,
        StepEvaluationStatus.AMBIGUOUS,
        StepEvaluationStatus.OCR_UNCERTAIN,
    }
)


def _map_step_errors(
    decision: LLMStepDecision,
    *,
    step_index: int,
    status: StepEvaluationStatus,
) -> list[StepError]:
    """Map adjudicator drafts to StepError; drop when evidence/status forbid taxonomy."""
    if status in _STATUSES_WITHOUT_TAXONOMY_ERRORS:
        return []

    mapped: list[StepError] = []
    for idx, draft in enumerate(decision.errors or [], start=1):
        evidence = (_sanitize_latex_text(draft.evidence) or "").strip()
        if not evidence:
            continue
        expected = MATH_ERROR_CODE_TO_CATEGORY.get(draft.error_code)
        if expected is None or draft.category != expected:
            continue
        mapped.append(
            StepError(
                error_id=f"err-s{step_index}-{idx:02d}",
                error_code=draft.error_code,
                category=draft.category,
                evidence=evidence,
                expected_correction=_sanitize_latex_text(draft.expected_correction),
                root_error_id=None,
                confidence=decision.confidence,
                verification_status=ErrorVerificationStatus.AI_DETECTED,
                teacher_note=None,
            )
        )
    return mapped


def _reconcile_decisions(
    decisions: list[LLMStepDecision], orders: list[int]
) -> list[LLMStepDecision]:
    """Make adjudicator decisions cover each rubric checkpoint exactly once.

    Handles a model that numbers checkpoints 1..N while the rubric uses other
    orders (positional remap), drops duplicate/unknown orders, and fills any
    missing checkpoint with a low-confidence AMBIGUOUS decision.
    """
    expected = sorted(orders)
    unique: dict[int, LLMStepDecision] = {}
    for decision in decisions:
        unique.setdefault(decision.checkpoint_step_order, decision)

    if (
        not set(unique) <= set(expected)
        and len(unique) == len(expected)
        and sorted(unique) == list(range(1, len(expected) + 1))
    ):
        remap = dict(zip(sorted(unique), expected, strict=True))
        unique = {
            remap[order]: decision.model_copy(
                update={"checkpoint_step_order": remap[order]}
            )
            for order, decision in unique.items()
        }

    if not set(unique) & set(orders):
        # Nothing usable: never fabricate a whole grade.
        raise GradingValidationError(
            "Adjudicator decisions must cover each rubric checkpoint exactly once"
        )

    repaired: list[LLMStepDecision] = []
    for order in orders:
        decision = unique.get(order)
        if decision is None:
            decision = LLMStepDecision(
                checkpoint_step_order=order,
                status=StepEvaluationStatus.AMBIGUOUS,
                feedback="AI không đánh giá được mốc này; giáo viên cần kiểm tra lại.",
                confidence=0.0,
            )
        repaired.append(decision)
    return repaired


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

        has_custom_scores = any(cp.max_score > 0.0 for cp in checkpoints)
        has_custom_weights = any(cp.relative_weight is not None for cp in checkpoints)

        if has_custom_scores:
            checkpoint_sum = sum(cp.max_score for cp in checkpoints)
            if checkpoint_sum > 0:
                scale_factor = max_possible_score / checkpoint_sum
                step_scores = [
                    round(cp.max_score * scale_factor, 2) for cp in checkpoints
                ]
            else:
                equal_score = round(max_possible_score / total_steps, 2)
                step_scores = [equal_score] * total_steps
        elif has_custom_weights:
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
        if step_scores and abs(diff) > 1e-4:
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

        raise GradingConfigurationError(
            "LLMAdjudicator is required; positional matching cannot safely grade student work."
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
        """Deep pedagogical evaluation using LLM Adjudicator with dynamic score scaling."""
        if not self._adjudicator:
            raise GradingConfigurationError("LLMAdjudicator is not configured.")

        checkpoints = reference_method.checkpoints or []
        step_max_scores = self.calculate_step_max_scores(
            checkpoints, max_possible_score
        )

        llm_response: LLMAdjudicationResponse = await self._adjudicator.adjudicate(
            raw_problem=raw_problem,
            student_steps=student_steps,
            method=reference_method,
        )

        # The adjudicator classifies checkpoints; scoring remains deterministic here.
        orders = [cp.step_order for cp in checkpoints]
        if len(set(orders)) != len(orders):
            raise GradingValidationError("Rubric checkpoint orders must be unique")

        def _decisions_cover_rubric(response: LLMAdjudicationResponse) -> bool:
            returned = [d.checkpoint_step_order for d in response.decisions]
            return set(returned) == set(orders) and len(returned) == len(set(returned))

        if not llm_response.is_valid_alternative_solution and not (
            _decisions_cover_rubric(llm_response)
        ):
            logger.warning(
                "Adjudicator decisions mismatch rubric (submission=%s question=%s "
                "method=%s): expected_orders=%s returned_orders=%s; retrying once",
                submission_id,
                question_id,
                reference_method.method_id,
                orders,
                [d.checkpoint_step_order for d in llm_response.decisions],
            )
            llm_response = await self._adjudicator.adjudicate(
                raw_problem=raw_problem,
                student_steps=student_steps,
                method=reference_method,
            )
            if not llm_response.is_valid_alternative_solution and not (
                _decisions_cover_rubric(llm_response)
            ):
                logger.error(
                    "Adjudicator decisions still mismatch rubric after retry "
                    "(submission=%s question=%s): expected_orders=%s returned_orders=%s",
                    submission_id,
                    question_id,
                    orders,
                    [d.checkpoint_step_order for d in llm_response.decisions],
                )
                # Do not discard the whole submission: repair what we can and
                # flag the rest as uncertain so a teacher reviews it.
                llm_response = llm_response.model_copy(
                    update={
                        "decisions": _reconcile_decisions(
                            llm_response.decisions, orders
                        )
                    }
                )
        decisions = {
            decision.checkpoint_step_order: decision
            for decision in llm_response.decisions
        }

        step_evaluations: list[StepEvaluation] = []
        first_error_seen = False
        uncertain = False
        alternative = llm_response.is_valid_alternative_solution
        for idx, cp in enumerate([] if alternative else checkpoints):
            decision = decisions[cp.step_order]
            status = StepEvaluationStatus.CORRECT if alternative else decision.status
            consequential = status == StepEvaluationStatus.CONSEQUENTIAL_ERROR
            penalized = status not in (
                StepEvaluationStatus.CORRECT,
                StepEvaluationStatus.CONSEQUENTIAL_ERROR,
            )
            deduction = step_max_scores[idx] if penalized else 0.0
            first_error = penalized and not first_error_seen
            first_error_seen = first_error_seen or penalized
            uncertain = (
                uncertain
                or decision.confidence < 0.8
                or status
                in (
                    StepEvaluationStatus.AMBIGUOUS,
                    StepEvaluationStatus.OCR_UNCERTAIN,
                )
            )
            step_evaluations.append(
                StepEvaluation(
                    step_index=idx + 1,
                    step_name=cp.name,
                    matched_key_step_id=f"checkpoint_{cp.step_order}",
                    matched_method_id=reference_method.method_id,
                    awarded_score=round(step_max_scores[idx] - deduction, 2),
                    max_score=step_max_scores[idx],
                    status=status,
                    is_first_meaningful_error=first_error,
                    consequential_error=consequential,
                    deduction=deduction,
                    feedback=_sanitize_latex_text(decision.feedback) or "",
                    verifier_type=VerifierType.LLM_ADJUDICATOR,
                    evidence=_sanitize_latex_text(decision.student_evidence),
                    confidence=decision.confidence,
                    errors=_map_step_errors(
                        decision, step_index=idx + 1, status=status
                    ),
                )
            )

        if alternative:
            allocations = llm_response.alternative_step_allocations
            indices = [a.student_step_index for a in allocations]
            if len(indices) != len(set(indices)) or not set(indices).issubset(
                {s.step_index for s in student_steps}
            ):
                raise GradingValidationError(
                    "Alternative allocation must reference unique existing student steps"
                )
            if (
                allocations
                and abs(sum(a.relative_weight for a in allocations) - 1.0) > 1e-6
            ):
                raise GradingValidationError(
                    "Alternative allocation weights must sum to 1"
                )
            remaining = round(max_possible_score, 2)
            for idx, allocation in enumerate(allocations):
                points = (
                    remaining
                    if idx == len(allocations) - 1
                    else min(
                        remaining,
                        round(max_possible_score * allocation.relative_weight, 2),
                    )
                )
                remaining = round(remaining - points, 2)
                uncertain = uncertain or allocation.confidence < 0.8
                step_evaluations.append(
                    StepEvaluation(
                        step_index=allocation.student_step_index,
                        step_name=_sanitize_latex_text(allocation.step_name),
                        status=StepEvaluationStatus.CORRECT,
                        awarded_score=points,
                        max_score=points,
                        deduction=0.0,
                        feedback=_sanitize_latex_text(allocation.feedback) or "",
                        evidence=_sanitize_latex_text(allocation.student_evidence),
                        confidence=allocation.confidence,
                        verifier_type=VerifierType.LLM_ADJUDICATOR,
                    )
                )

        suggested_score = max(
            0.0, max_possible_score - sum(step.deduction for step in step_evaluations)
        )
        risk_level = ReviewRiskLevel.LOW_RISK_READY_FOR_QUICK_APPROVAL
        review_reasons = []
        if uncertain:
            risk_level = ReviewRiskLevel.HIGH_RISK_MANDATORY_REVIEW
            review_reasons.append(
                "AI chưa chắc chắn về bằng chứng hoặc tính đúng đắn của bài làm."
            )
        elif alternative or not llm_response.overall_method_matched:
            risk_level = ReviewRiskLevel.MEDIUM_RISK_REVIEW_RECOMMENDED
            review_reasons.append(
                "Cần giáo viên kiểm tra cách giải khác hoặc mức độ khớp barem."
            )
        elif _only_final_step_marked_wrong(step_evaluations):
            # Every earlier step agrees with the rubric but the conclusion does not: that is
            # also what a rubric with a wrong final answer looks like, so never quick-approve it.
            risk_level = ReviewRiskLevel.MEDIUM_RISK_REVIEW_RECOMMENDED
            review_reasons.append(
                "Các bước trước đều đúng nhưng bước cuối bị trừ điểm; "
                "cần kiểm tra lại đáp số trong barem trước khi duyệt."
            )

        return EssayGradingResult(
            submission_id=submission_id,
            question_id=question_id,
            reference_id=reference_method.method_id,
            reference_version=1,
            detected_method_id=(
                None
                if alternative or not llm_response.overall_method_matched
                else reference_method.method_id
            ),
            detected_method_name=(
                llm_response.alternative_solution_explanation
                if alternative
                else (
                    reference_method.method_name
                    if llm_response.overall_method_matched
                    else None
                )
            ),
            detected_alternative_method=alternative,
            method_match_confidence=min(
                (d.confidence for d in llm_response.decisions), default=0.0
            ),
            max_possible_score=max_possible_score,
            suggested_score=round(suggested_score, 2),
            step_evaluations=step_evaluations,
            review_status=risk_level,
            teacher_review_reasons=review_reasons,
            overall_feedback=_sanitize_latex_text(llm_response.reasoning_summary),
            tier1_fully_resolved=False,
            llm_adjudication_used=True,
        )


def _only_final_step_marked_wrong(step_evaluations: list[StepEvaluation]) -> bool:
    """True when all steps but the last are correct and the last one lost points."""
    if len(step_evaluations) < 2:
        return False
    *earlier, last = step_evaluations
    return all(step.status == StepEvaluationStatus.CORRECT for step in earlier) and (
        last.status != StepEvaluationStatus.CORRECT or last.deduction > 0
    )
