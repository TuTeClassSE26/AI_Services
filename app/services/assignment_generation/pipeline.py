"""Run blueprint allocation, then generate and verify each question."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from app.core.config import Settings
from app.schemas.assignment_generation import (
    AssignmentGenerationResult,
    GeneratedEssay,
    GeneratedMcq,
    GeneratedTrueFalse,
    QuestionBlueprint,
    QuestionKind,
    TeacherRequest,
    VerificationStatus,
)
from app.services.assignment_generation.blueprint import BlueprintError, build_blueprint
from app.services.assignment_generation.context_builder import (
    GenerationContext,
    build_generation_context,
)
from app.services.assignment_generation.generators import (
    StructuredLLM,
    generate_essay_stem,
    generate_mcq_draft,
    generate_true_false_draft,
)
from app.services.assignment_generation.quality_gate import (
    FORM_REASONS,
    NO_COMPATIBLE_CHECKER,
    check_question_quality,
    flag_in_assignment_duplicates,
)
from app.services.assignment_generation.verifiers import (
    unverified_essay,
    verify_essay,
    verify_mcq,
    verify_true_false,
)
from app.services.essay_grading.rubric_generator import RubricGeneratorService

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[int, int], Awaitable[None]]
GeneratedItem = GeneratedMcq | GeneratedTrueFalse | GeneratedEssay


class AssignmentGenerationPipeline:
    """Compose one verified question per blueprint slot."""

    def __init__(
        self,
        settings: Settings,
        retrieval: object,
        llm: StructuredLLM,
        rubric_generator: RubricGeneratorService,
    ) -> None:
        self._settings = settings
        self._retrieval = retrieval
        self._llm = llm
        self._rubric_generator = rubric_generator

    async def run(
        self,
        request: TeacherRequest,
        *,
        on_progress: ProgressCallback | None = None,
    ) -> AssignmentGenerationResult:
        if request.question_count > self._settings.assignment_generation_max_questions:
            raise BlueprintError(
                "question_count exceeds assignment_generation_max_questions"
            )
        blueprints = build_blueprint(request)
        if on_progress is not None:
            await on_progress(0, len(blueprints))

        semaphore = asyncio.Semaphore(self._settings.assignment_generation_concurrency)
        completed = 0
        progress_lock = asyncio.Lock()
        chunk_lock = asyncio.Lock()
        used_chunk_ids: set[str] = set()

        async def run_one(blueprint: QuestionBlueprint) -> GeneratedItem:
            nonlocal completed
            async with semaphore:
                async with chunk_lock:
                    context = await build_generation_context(
                        self._retrieval,
                        request,
                        blueprint,
                        exclude_chunk_ids=set(used_chunk_ids),
                    )
                    used_chunk_ids.update(context.chunk_ids)
                question = await self._generate_with_retry(request, blueprint, context)
            async with progress_lock:
                completed += 1
                if on_progress is not None:
                    await on_progress(completed, len(blueprints))
            return question

        questions = list(await asyncio.gather(*(run_one(slot) for slot in blueprints)))
        questions.sort(key=lambda question: question.sequence)
        flag_in_assignment_duplicates(questions)
        return AssignmentGenerationResult(questions=questions)

    async def _generate_with_retry(
        self,
        request: TeacherRequest,
        blueprint: QuestionBlueprint,
        context: GenerationContext,
    ) -> GeneratedItem:
        attempts = self._settings.assignment_generation_max_retries_per_question + 1
        best: GeneratedItem | None = None
        for _ in range(attempts):
            question = await self._generate_once(request, blueprint, context)
            if question.verification_status == VerificationStatus.PASSED:
                return question
            if best is None or _is_better_attempt(question, best):
                best = question
            if not _should_retry(question):
                break
        if best is None:
            raise BlueprintError(f"question {blueprint.sequence} was not generated")
        return best

    async def _generate_once(
        self,
        request: TeacherRequest,
        blueprint: QuestionBlueprint,
        context: GenerationContext,
    ) -> GeneratedItem:
        include_solution = self._settings.assignment_generation_include_solution
        if blueprint.question_type == QuestionKind.MCQ:
            draft = await generate_mcq_draft(
                self._llm,
                blueprint,
                context,
                include_solution=include_solution,
            )
            question: GeneratedItem = verify_mcq(blueprint, draft, context.chunk_ids)
        elif blueprint.question_type == QuestionKind.TRUE_FALSE:
            draft = await generate_true_false_draft(
                self._llm,
                blueprint,
                context,
                include_solution=include_solution,
            )
            question = verify_true_false(blueprint, draft, context.chunk_ids)
        else:
            draft = await generate_essay_stem(self._llm, blueprint, context)
            question = await self._generate_essay(request, blueprint, draft.stem, context.chunk_ids)

        quality_reasons = _form_reasons(question, context.source_problems)
        if quality_reasons:
            question.verification_status = VerificationStatus.NEEDS_REVIEW
            for reason in quality_reasons:
                if reason not in question.reject_reasons:
                    question.reject_reasons.append(reason)
        return question

    async def _generate_essay(
        self,
        request: TeacherRequest,
        blueprint: QuestionBlueprint,
        stem: str,
        chunk_ids: list[str],
    ) -> GeneratedEssay:
        try:
            rubric = await self._rubric_generator.generate_rubric_for_question(
                raw_problem=stem,
                question_id=f"generated-{blueprint.sequence}",
                subject=request.subject,
                grade=request.grade,
                topic=blueprint.topic,
                lesson_context=request.lesson_context,
            )
        except Exception as error:
            logger.warning(
                "Essay reference generation failed for sequence=%s: %s",
                blueprint.sequence,
                error,
            )
            return unverified_essay(blueprint, stem, str(error) or "reference generation failed", chunk_ids)
        return verify_essay(blueprint, stem, rubric, chunk_ids)


def _should_retry(question: GeneratedItem) -> bool:
    """Retry only when another write can change a form or solver miss."""
    return any(reason != NO_COMPATIBLE_CHECKER for reason in question.reject_reasons)


def _form_defect_count(question: GeneratedItem) -> int:
    return sum(1 for reason in question.reject_reasons if reason in FORM_REASONS)


def _is_better_attempt(candidate: GeneratedItem, current: GeneratedItem) -> bool:
    """Prefer a checked key, then the draft with fewer form defects."""
    candidate_key = _has_checked_key(candidate)
    current_key = _has_checked_key(current)
    if candidate_key != current_key:
        return candidate_key
    return _form_defect_count(candidate) < _form_defect_count(current)


def _has_checked_key(question: GeneratedItem) -> bool:
    return isinstance(question, GeneratedMcq) and bool(question.correct_labels)


def _form_reasons(question: GeneratedItem, source_problems: list[str]) -> list[str]:
    if isinstance(question, GeneratedMcq):
        return check_question_quality(
            question.stem,
            source_problems,
            parts=[choice.content for choice in question.choices],
            labels=[choice.label for choice in question.choices],
            expected_part_count=4,
        )
    if isinstance(question, GeneratedTrueFalse):
        return check_question_quality(
            question.stem,
            source_problems,
            parts=[statement.content for statement in question.statements],
            labels=[statement.id for statement in question.statements],
        )
    return check_question_quality(question.stem, source_problems)
