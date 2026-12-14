"""Deterministic orchestration for AI Essay Grading & Rubric Generation (RAG + Multi-Tier Grading)."""

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Literal, overload

from pydantic import ValidationError

from app.core.exceptions import GradingValidationError
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
from app.schemas.essay_grading import (
    EssayGradingResult,
    ExtractedStudentStep,
    LessonContext,
    ReviewRiskLevel,
)
from app.schemas.essay_grading import (
    SolutionMethod as EssaySolutionMethod,
)
from app.services.essay_grading.retrieval_service import HybridRetrievalService
from app.services.essay_grading.rubric_generator import (
    RubricGeneratorService,
)
from app.services.essay_grading.step_alignment_service import StepAlignmentService

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class EssayGradingInput:
    """Input parameters for evaluating a single essay question."""

    submission_id: str
    question_id: str
    raw_problem: str
    student_steps: list[ExtractedStudentStep]
    max_possible_score: float = 1.0
    reference_method: (
        SolutionMethod | EssaySolutionMethod | dict[str, Any] | Any | None
    ) = None
    lesson_context: LessonContext | None = None
    subject: str = "Toán"
    grade: int | None = None
    topic: str | None = None


class EssayGradingPipeline:
    """Coordinates RAG retrieval, Rubric Synthesis, and Step Alignment for Essay Grading."""

    def __init__(
        self,
        step_alignment_service: StepAlignmentService,
        retrieval_service: HybridRetrievalService,
        rubric_generator: RubricGeneratorService,
    ) -> None:
        self._step_alignment_service = step_alignment_service
        self._retrieval_service = retrieval_service
        self._rubric_generator = rubric_generator

    @property
    def rubric_generator(self) -> RubricGeneratorService:
        """Return the injected rubric generation dependency."""
        return self._rubric_generator

    async def grade_single_question(
        self, grading_input: EssayGradingInput
    ) -> EssayGradingResult:
        """Run the full multi-tier grading pipeline for a single essay question.

        Args:
            grading_input: Parameters containing student answer steps, question info,
                optional teacher rubric, and lesson context.

        Returns:
            Structured grading result including suggested score, step-by-step
            evaluations, and review risk level.

        Raises:
            PermanentJobError: If the input data is structurally invalid.
            RetryableJobError: If external services fail transiently.
        """
        self._validate_student_work(grading_input)
        logger.info(
            "Running EssayGradingPipeline for submission=%s, question=%s",
            grading_input.submission_id,
            grading_input.question_id,
        )

        ref_method = self._extract_solution_method(grading_input.reference_method)
        if grading_input.reference_method is not None and ref_method is None:
            raise GradingValidationError("Reference rubric has no usable checkpoints")
        is_auto_generated = False
        warning_msg = None

        logger.info(
            "Stage 1 Check: extracted_ref_method=%s (checkpoints count=%d)",
            ref_method.method_id if ref_method else None,
            (
                len(ref_method.checkpoints)
                if (ref_method and ref_method.checkpoints)
                else 0
            ),
        )

        # Stage 1: Rubric Resolution (Teacher provided vs Fallback RAG + Synthesis)
        if ref_method and ref_method.checkpoints:
            logger.info(
                "Stage 1: Using Teacher-provided rubric method=%s (%d checkpoints) for question=%s",
                ref_method.method_id,
                len(ref_method.checkpoints),
                grading_input.question_id,
            )
        else:
            is_auto_generated = True
            lesson_info_str = (
                f"bài học '{grading_input.lesson_context.lesson_title}'"
                if (
                    grading_input.lesson_context
                    and grading_input.lesson_context.lesson_title
                )
                else "SGK"
            )
            warning_msg = (
                f"Chưa có barem chính thức. AI tạo barem tạm từ {lesson_info_str}; "
                "vui lòng kiểm tra trước khi công bố điểm."
            )
            logger.info(
                "Stage 1: No teacher rubric found. Triggering Fallback RAG + LLM Rubric Generation for question=%s",
                grading_input.question_id,
            )
            generated_rubric = (
                await self._rubric_generator.generate_rubric_for_question(
                    raw_problem=grading_input.raw_problem,
                    question_id=grading_input.question_id,
                    subject=grading_input.subject,
                    grade=grading_input.grade,
                    topic=grading_input.topic,
                    lesson_context=grading_input.lesson_context,
                    max_score=grading_input.max_possible_score,
                )
            )
            ref_method = generated_rubric.solution_method
            if generated_rubric.common_pitfalls and not ref_method.common_pitfalls:
                ref_method = ref_method.model_copy(
                    update={"common_pitfalls": list(generated_rubric.common_pitfalls)}
                )
            generated_alternatives = [
                m
                for m in generated_rubric.methods
                if not m.is_primary and m.checkpoints
            ]
            if generated_alternatives and not ref_method.alternative_methods:
                ref_method = ref_method.model_copy(
                    update={"alternative_methods": generated_alternatives}
                )
            if not ref_method.checkpoints:
                raise GradingValidationError(
                    "Generated rubric has no usable checkpoints"
                )

        # Stage 2: Step Alignment & Multi-Tier Verification (Deterministic + LLM Adjudication)
        logger.info(
            "Stage 2: Evaluating %d student steps against rubric method=%s",
            len(grading_input.student_steps),
            ref_method.method_id if ref_method else "unknown",
        )
        grading_result: EssayGradingResult = (
            await self._step_alignment_service.evaluate_steps_tiered(
                raw_problem=grading_input.raw_problem,
                student_steps=grading_input.student_steps,
                reference_method=ref_method,
                max_possible_score=grading_input.max_possible_score,
                submission_id=grading_input.submission_id,
                question_id=grading_input.question_id,
                subject=grading_input.subject,
                grade=grading_input.grade,
            )
        )

        # Stage 3: Post-processing metadata and contextual flags
        grading_result.is_auto_generated_rubric = is_auto_generated
        grading_result.warning_message = warning_msg
        grading_result.lesson_context = grading_input.lesson_context

        if (
            is_auto_generated
            and grading_result.review_status
            == ReviewRiskLevel.LOW_RISK_READY_FOR_QUICK_APPROVAL
        ):
            grading_result.review_status = (
                ReviewRiskLevel.MEDIUM_RISK_REVIEW_RECOMMENDED
            )
            reason = "Barem được sinh tự động nên cần giáo viên duyệt nhanh trước khi phê duyệt."
            if reason not in grading_result.teacher_review_reasons:
                grading_result.teacher_review_reasons.append(reason)
            logger.info(
                "Risk level elevated for question=%s: auto-generated rubric requires teacher review.",
                grading_input.question_id,
            )

        logger.info(
            "EssayGradingPipeline finished question_id=%s review_status=%s",
            grading_input.question_id,
            grading_result.review_status,
        )
        return grading_result

    @overload
    async def grade_submission_batch(
        self,
        grading_inputs: list[EssayGradingInput],
        max_concurrency: int = 5,
        return_exceptions: Literal[False] = False,
    ) -> list[EssayGradingResult]: ...

    @overload
    async def grade_submission_batch(
        self,
        grading_inputs: list[EssayGradingInput],
        max_concurrency: int = 5,
        *,
        return_exceptions: Literal[True],
    ) -> list[EssayGradingResult | Exception]: ...

    async def grade_submission_batch(
        self,
        grading_inputs: list[EssayGradingInput],
        max_concurrency: int = 5,
        return_exceptions: bool = False,
    ) -> list[EssayGradingResult] | list[EssayGradingResult | Exception]:
        """Evaluate all essay questions of a submission in parallel with concurrency limit.

        Args:
            grading_inputs: List of single question grading inputs.
            max_concurrency: Maximum number of concurrent grading tasks allowed.
            return_exceptions: When True, a question that fails yields its exception in
                place of a result instead of failing (and re-billing) the whole submission.

        Returns:
            List of grading results (or exceptions) corresponding to each input question.
        """
        logger.info(
            "Executing batch grading pipeline for %d questions (concurrency=%d)",
            len(grading_inputs),
            max_concurrency,
        )
        semaphore = asyncio.Semaphore(max_concurrency)

        # Validate the entire batch before any provider calls are scheduled.
        for grading_input in grading_inputs:
            self._validate_student_work(grading_input)

        async def _grade_with_sem(inp: EssayGradingInput) -> EssayGradingResult:
            async with semaphore:
                return await self.grade_single_question(inp)

        tasks = [_grade_with_sem(inp) for inp in grading_inputs]
        if not return_exceptions:
            return await asyncio.gather(*tasks)

        outcomes = await asyncio.gather(*tasks, return_exceptions=True)
        results: list[EssayGradingResult | Exception] = []
        for outcome in outcomes:
            if isinstance(outcome, Exception) or not isinstance(outcome, BaseException):
                results.append(outcome)
            else:
                # Cancellation and interpreter exits are not a question's failure: propagate them.
                raise outcome
        return results

    @staticmethod
    def _validate_student_work(grading_input: EssayGradingInput) -> None:
        if not any(step.raw_text.strip() for step in grading_input.student_steps):
            raise GradingValidationError(
                "Student work is empty; extract the answer before grading"
            )

    @staticmethod
    def _extract_solution_method(raw_ref: Any) -> SolutionMethod | None:
        """Convert reference method input into a SolutionMethod domain object with flexible C# backend mapping."""
        if not raw_ref:
            return None
        if isinstance(raw_ref, SolutionMethod) and raw_ref.checkpoints:
            return raw_ref

        import json

        if isinstance(raw_ref, str) and raw_ref.strip().startswith("{"):
            try:
                raw_ref = json.loads(raw_ref)
            except (ValueError, TypeError, ValidationError) as error:
                raise GradingValidationError("Invalid reference rubric") from error

        if hasattr(raw_ref, "model_dump"):
            try:
                raw_ref = raw_ref.model_dump()
            except (ValueError, TypeError, ValidationError) as error:
                raise GradingValidationError("Invalid reference rubric") from error

        if isinstance(raw_ref, dict):
            root_pitfalls = [
                str(p).strip()
                for p in (
                    raw_ref.get("commonPitfalls")
                    or raw_ref.get("common_pitfalls")
                    or []
                )
                if isinstance(p, str) and p.strip()
            ]
            # A full rubric may contain several methods. Prefer the explicit primary.
            methods = raw_ref.get("methods") or []
            if methods:
                ordered = sorted(
                    methods,
                    key=lambda m: not (m.get("isPrimary") or m.get("is_primary")),
                )
                for candidate in ordered:
                    method = EssayGradingPipeline._extract_solution_method(candidate)
                    if method and method.checkpoints:
                        if root_pitfalls and not method.common_pitfalls:
                            method = method.model_copy(
                                update={"common_pitfalls": root_pitfalls}
                            )
                        # The other methods of the rubric are accepted ways to solve it too.
                        alternatives = [
                            alt
                            for other in ordered
                            if other is not candidate
                            for alt in [
                                EssayGradingPipeline._extract_solution_method(other)
                            ]
                            if alt and alt.checkpoints
                        ]
                        if alternatives and not method.alternative_methods:
                            method = method.model_copy(
                                update={
                                    "alternative_methods": [
                                        alt.model_copy(update={"is_primary": False})
                                        for alt in alternatives
                                    ]
                                }
                            )
                        return method
            # Attempt direct validation ONLY if checkpoints are present and non-empty
            try:
                val_method = SolutionMethod.model_validate(raw_ref)
                if val_method.checkpoints:
                    return val_method
            except ValidationError:
                logger.debug("Reference rubric requires Backend DTO mapping")

            # Flexible mapper for C# Backend Rubric Dto formats (including RubricDto with steps)
            method_id = (
                raw_ref.get("methodId")
                or raw_ref.get("method_id")
                or raw_ref.get("rubricId")
                or raw_ref.get("id")
                or "TEACHER_RUBRIC"
            )
            method_name = (
                raw_ref.get("methodName")
                or raw_ref.get("method_name")
                or raw_ref.get("title")
                or raw_ref.get("name")
                or "Barem của Giáo viên"
            )

            raw_checkpoints = (
                raw_ref.get("checkpoints")
                or raw_ref.get("criteria")
                or raw_ref.get("steps")
                or raw_ref.get("keySteps")
                or raw_ref.get("key_steps")
                or raw_ref.get("rubricItems")
                or raw_ref.get("items")
                or []
            )

            checkpoints: list[SemanticCheckpoint] = []
            for idx, item in enumerate(raw_checkpoints, 1):
                if isinstance(item, dict):
                    order = (
                        item.get("stepOrder")
                        or item.get("step_order")
                        or item.get("stepIndex")
                        or item.get("step_index")
                        or item.get("stepNumber")
                        or item.get("step_number")
                        or item.get("order")
                        or item.get("index")
                        or idx
                    )
                    name = (
                        item.get("name")
                        or item.get("title")
                        or item.get("description")
                        or item.get("criteria")
                        or f"Mốc {order}"
                    )
                    expected = (
                        item.get("expectedOutcome")
                        or item.get("expected_outcome")
                        or item.get("solutionKey")
                        or item.get("solution_key")
                        or item.get("expectedResult")
                        or item.get("expected_result")
                        or item.get("mathematicalExpression")
                        or item.get("mathematical_expression")
                        or item.get("description")
                        or item.get("content")
                        or item.get("criterion")
                        or ""
                    )
                    points = float(
                        item.get("maxScore")
                        or item.get("max_score")
                        or item.get("points")
                        or item.get("score")
                        or 0.0
                    )
                    rel_weight = (
                        float(
                            item["relativeWeight"]
                            if item.get("relativeWeight") is not None
                            else item["relative_weight"]
                        )
                        if (
                            item.get("relativeWeight") is not None
                            or item.get("relative_weight") is not None
                        )
                        else None
                    )
                    is_mandatory = bool(
                        item.get("isMandatory")
                        if "isMandatory" in item
                        else item.get("is_mandatory", True)
                    )

                    checkpoints.append(
                        SemanticCheckpoint(
                            step_order=int(order),
                            name=str(name),
                            expected_outcome=str(expected),
                            criteria=str(item.get("criteria") or ""),
                            max_score=points,
                            relative_weight=rel_weight,
                            is_mandatory=is_mandatory,
                        )
                    )

            if checkpoints:
                return SolutionMethod(
                    method_id=str(method_id),
                    method_name=str(method_name),
                    is_primary=True,
                    checkpoints=checkpoints,
                    common_pitfalls=root_pitfalls,
                    alternative_methods=[
                        alt.model_copy(update={"is_primary": False})
                        for raw_alt in (
                            raw_ref.get("alternative_methods")
                            or raw_ref.get("alternativeMethods")
                            or []
                        )
                        for alt in [
                            EssayGradingPipeline._extract_solution_method(raw_alt)
                        ]
                        if alt and alt.checkpoints
                    ],
                )

        return None
