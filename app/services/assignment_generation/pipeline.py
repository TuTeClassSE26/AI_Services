"""Run blueprint allocation, then generate and verify questions in kind batches."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import TypeVar, cast

from app.core.config import Settings
from app.schemas.assignment_generation import (
    AssignmentGenerationResult,
    GeneratedEssay,
    GeneratedMcq,
    GeneratedTrueFalse,
    McqChoice,
    McqDraft,
    McqDraftWithSolution,
    QuestionBlueprint,
    QuestionKind,
    TeacherRequest,
    TrueFalseDraft,
    TrueFalseDraftWithSolution,
    TrueFalseStatement,
    VerificationStatus,
    VisualRole,
)
from app.schemas.chunk import SolutionMethod
from app.services.assignment_generation.blueprint import BlueprintError, build_blueprint
from app.services.assignment_generation.context_builder import (
    GenerationContext,
    build_generation_context,
)
from app.services.assignment_generation.curriculum import (
    scope_feedback,
    scope_rule,
    scope_violations,
)
from app.services.assignment_generation.debug_trace import (
    AssignmentGenDebugTrace,
    TracingStructuredLLM,
)
from app.services.assignment_generation.figure_checks import (
    FIGURE_BELOW_DIFFICULTY,
    check_figure_answer,
)
from app.services.assignment_generation.figure_first import (
    FigureEssayDraft,
    FigureMcqDraft,
    FigureMcqDraftWithSolution,
    FigureTrueFalseDraft,
    FigureTrueFalseDraftWithSolution,
    accepts_figure_question,
    attach_figure_ir,
    demote_figure_question_to_text,
    figure_domain,
    generate_figure_question_draft,
    generate_figure_source,
    salvage_figure_question,
    split_figure_data,
    with_figure_data,
)
from app.services.assignment_generation.figures.catalog import (
    FIGURE_FAMILIES,
    example_topic,
    pick_example,
)
from app.services.assignment_generation.figures.complexity import (
    figure_quality_feedback,
)
from app.services.assignment_generation.generators import (
    RetryConstraints,
    StructuredLLM,
    generate_essay_stem,
    generate_essay_stem_batch,
    generate_mcq_batch,
    generate_mcq_draft,
    generate_true_false_batch,
    generate_true_false_draft,
    strip_sequence_prefix,
)
from app.services.assignment_generation.latex_repair import repair_generated_item
from app.services.assignment_generation.llm_review_fix import solve_essay
from app.services.assignment_generation.pattern_fingerprint import (
    PATTERN_DRIFT,
    fingerprints_similar,
    normalize_pattern_text,
    pattern_fingerprint,
    pick_locked_concept,
)
from app.services.assignment_generation.quality_gate import (
    FORM_REASONS,
    check_question_quality,
    flag_in_assignment_duplicates,
    flag_in_assignment_pattern_collisions,
)
from app.services.assignment_generation.verification_cascade import (
    verify_essay_cascade,
    verify_mcq_cascade,
    verify_true_false_cascade,
)
from app.services.assignment_generation.verifiers import (
    accept_essay_unchecked,
    accept_mcq_unchecked,
    accept_true_false_unchecked,
    unverified_essay,
)
from app.services.assignment_generation.visual_affinity import slot_place
from app.services.essay_grading.rubric_generator import (
    FULL_RAG_CONTEXT_MIN_SIMILARITY,
    GeneratedRubricResult,
    RubricGeneratorService,
)
from app.services.figure_ir.codec import summary_of

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[int, int], Awaitable[None]]
GeneratedItem = GeneratedMcq | GeneratedTrueFalse | GeneratedEssay
_TItem = TypeVar("_TItem", bound=GeneratedItem)
_TDraft = TypeVar(
    "_TDraft", bound=McqDraft | TrueFalseDraft | TrueFalseDraftWithSolution
)
OPENAI_PROMPT_REJECTED = "openai_prompt_rejected"
FIGURE_ATTEMPTS = 2
# The slot was meant to carry a figure but none could be drawn: it is kept as a
# self-contained text item and the teacher is told, never silently.
FIGURE_NOT_DRAWN = "figure_not_drawn"


def is_openai_prompt_rejected(error: BaseException) -> bool:
    """True when OpenAI refused the prompt (policy / invalid_prompt)."""
    text = str(error).lower()
    return "invalid_prompt" in text or "usage policy" in text


class AssignmentGenerationPipeline:
    """Compose verified questions, writing each kind in one LLM batch."""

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
        self._trace: AssignmentGenDebugTrace | None = None
        self._active_llm: StructuredLLM = llm

    async def run(
        self,
        request: TeacherRequest,
        *,
        on_progress: ProgressCallback | None = None,
        job_id: str | None = None,
    ) -> AssignmentGenerationResult:
        """Run assignment generation and report its result."""
        if request.question_count > self._settings.assignment_generation_max_questions:
            raise BlueprintError(
                "question_count exceeds assignment_generation_max_questions"
            )
        resolved_job_id = job_id or f"preview-{uuid.uuid4().hex[:12]}"
        trace = AssignmentGenDebugTrace.maybe_create(
            self._settings, job_id=resolved_job_id
        )
        original_llm = self._llm
        original_rubric_llm = getattr(self._rubric_generator, "_llm_client", None)
        self._trace = trace
        if trace is not None:
            wrapped = TracingStructuredLLM(original_llm, trace)
            self._active_llm = wrapped
            if original_rubric_llm is not None:
                self._rubric_generator._llm_client = wrapped  # type: ignore[assignment]
        else:
            self._active_llm = original_llm

        try:
            result = await self._run_inner(request, on_progress=on_progress)
            if trace is not None:
                trace.set_final_questions(result.questions)
            return result
        except Exception as error:
            if trace is not None:
                trace.set_error(error)
            raise
        finally:
            self._active_llm = original_llm
            if original_rubric_llm is not None:
                self._rubric_generator._llm_client = original_rubric_llm
            if trace is not None:
                trace.flush()
            self._trace = None

    async def _run_inner(
        self,
        request: TeacherRequest,
        *,
        on_progress: ProgressCallback | None = None,
    ) -> AssignmentGenerationResult:
        blueprints = build_blueprint(request)
        total = len(blueprints)
        if on_progress is not None:
            await on_progress(0, total)

        used_chunk_ids: set[str] = set()
        questions: list[GeneratedItem] = []
        completed = 0

        text_slots: list[QuestionBlueprint] = []
        figure_fallbacks: set[int] = set()
        # Figures already written per family, so later slots use other configurations.
        drawn_by_family: dict[str, list[str]] = {}
        for slot in blueprints:
            if slot.visual_role == VisualRole.NONE or not slot.visual_family:
                text_slots.append(slot)
                continue
            family_name = slot.visual_family or ""
            drawn = drawn_by_family.setdefault(family_name, [])
            try:
                figure_question = await self._generate_figure_question(
                    request,
                    slot,
                    used_chunk_ids,
                    variant=len(drawn),
                    avoid=tuple(drawn),
                )
            except (
                Exception
            ) as error:  # noqa: BLE001 - one figure must not sink the assignment
                logger.warning(
                    "Figure question failed for slot %s (%s); generating it as text: %s",
                    slot.sequence,
                    family_name,
                    error,
                    exc_info=True,
                )
                figure_question = None
            if figure_question is None:
                figure_fallbacks.add(slot.sequence)
                text_slots.append(_without_figure(slot))
                continue
            if figure_question.figure_source:
                drawn.append(figure_question.figure_source)
            if (
                figure_question.figure_source
                and figure_question.visual_role == VisualRole.DATA
            ):
                figure_question.text_fallback_stem = demote_figure_question_to_text(
                    figure_question, figure_question.figure_source
                ).stem
            questions.append(figure_question)
            completed += 1
            if on_progress is not None:
                await on_progress(completed, total)

        groups: OrderedDict[QuestionKind, list[QuestionBlueprint]] = OrderedDict()
        for slot in text_slots:
            groups.setdefault(slot.question_type, []).append(slot)

        for slots in groups.values():
            self._set_trace_phase("batch_generate")
            contexts: dict[int, GenerationContext] = {}
            for slot in slots:
                slot_context = await build_generation_context(
                    self._retrieval,
                    request,
                    slot,
                    exclude_chunk_ids=set(used_chunk_ids),
                )
                contexts[slot.sequence] = slot_context
                used_chunk_ids.update(slot_context.chunk_ids)
            try:
                batch_questions = await self._generate_kind_batch(
                    request, slots, contexts
                )
            except Exception as error:
                if not is_openai_prompt_rejected(error):
                    raise
                logger.warning(
                    "OpenAI prompt rejected for %s batch; keeping prior questions "
                    "and marking %s slot(s) for review: %s",
                    slots[0].question_type.value,
                    len(slots),
                    error,
                )
                batch_questions = {
                    slot.sequence: _placeholder_question(
                        slot, contexts[slot.sequence].chunk_ids
                    )
                    for slot in slots
                }
            repaired = await self._repair_failed(
                request,
                slots,
                batch_questions,
                used_chunk_ids,
                kept_questions=questions,
            )
            questions.extend(repaired)
            completed += len(slots)
            if on_progress is not None:
                await on_progress(completed, total)

        for question in questions:
            if (
                question.sequence in figure_fallbacks
                and FIGURE_NOT_DRAWN not in question.reject_reasons
            ):
                question.reject_reasons.append(FIGURE_NOT_DRAWN)
        questions.sort(key=lambda question: question.sequence)
        flag_in_assignment_duplicates(questions)
        flag_in_assignment_pattern_collisions(questions)
        return AssignmentGenerationResult(questions=questions)

    async def _generate_figure_question(
        self,
        request: TeacherRequest,
        slot: QuestionBlueprint,
        used_chunk_ids: set[str],
        *,
        variant: int = 0,
        avoid: tuple[str, ...] = (),
    ) -> GeneratedItem | None:
        """Draft figure and question together, then repair only failed candidates.

        ``variant`` picks a different starting configuration for each figure of the
        same family, and every retry moves on to the next one; ``avoid`` lists the
        figures already in the assignment so the model does not repeat them.
        """
        family = FIGURE_FAMILIES.get(slot.visual_family or "")
        if family is None:
            return None
        context = await build_generation_context(
            self._retrieval,
            request,
            slot,
            exclude_chunk_ids=set(used_chunk_ids),
        )
        # The slot's own chapter and lesson, when the request names them per slot.
        chapter, scope_topic = slot_place(slot, request.chapter)
        scope = scope_rule(request.grade, chapter, scope_topic)

        def out_of_scope(text: str) -> bool:
            return bool(scope_violations(text, request.grade, chapter, scope_topic))

        example_for = example_topic(slot.lesson or slot.topic, chapter)
        example = pick_example(
            family, example_for, variant, slot.difficulty, out_of_scope
        )
        parsed_source: str | None = None
        previous_failed: str | None = None
        feedback: str | None = None
        # Drawable but too simple for the level: used only when nothing better comes.
        simple_source: str | None = None
        last_question: GeneratedItem | None = None

        async def judge(source: str) -> tuple[bool, str]:
            """(drawable, why it is too simple or "")."""
            if await figure_domain(source, slot.question_type) not in family.domains:
                return False, ""
            outside = scope_feedback(
                summary_of(source), request.grade, chapter, scope_topic
            )
            if outside:
                # Drawn with a later chapter's knowledge: never kept, rewritten with the reason.
                return False, outside
            # Every family is held to the construction its level needs (figures.levels).
            return True, figure_quality_feedback(
                source, slot.difficulty, family.name, request.grade
            )

        def checked(question: GeneratedItem, source: str) -> GeneratedItem:
            question = salvage_figure_question(question, source)
            # The key is measured on the figure whenever its data fix the asked value.
            return check_figure_answer(question, source)

        self._set_trace_phase("figure_question", slot.sequence)
        draft = await generate_figure_question_draft(
            self._active_llm,
            slot,
            context,
            family,
            include_solution=self._settings.assignment_generation_include_solution,
            example=example,
            avoid=avoid,
            scope=scope,
            grade=request.grade,
        )
        source, ir_note = attach_figure_ir(
            draft.figure_source, getattr(draft, "figure_ir", None), family, draft.stem
        )
        drawable, too_simple = await judge(source)
        if drawable and not too_simple:
            parsed_source = source
            figure_slot = slot.model_copy(update={"figure_source": source})
            question = await self._finalize_figure_draft(
                request, figure_slot, draft, context
            )
            question = checked(question, source)
            last_question = question
            if accepts_figure_question(question, source):
                used_chunk_ids.update(context.chunk_ids)
                return question
        else:
            previous_failed = source
            feedback = too_simple or (ir_note if not drawable else "") or None
            if drawable:
                simple_source = source

        for attempt in range(FIGURE_ATTEMPTS):
            self._set_trace_phase("figure_source", slot.sequence)
            if parsed_source is None:
                figure_source, ir_note = await generate_figure_source(
                    self._active_llm,
                    slot,
                    context,
                    family,
                    example=pick_example(
                        family,
                        example_for,
                        variant + attempt + 1,
                        slot.difficulty,
                        out_of_scope,
                    ),
                    previous_failed=previous_failed,
                    avoid=avoid,
                    feedback=feedback,
                    scope=scope,
                    grade=request.grade,
                )
                drawable, too_simple = await judge(figure_source)
                if not drawable or too_simple:
                    previous_failed = figure_source
                    feedback = too_simple or (ir_note if not drawable else "") or None
                    if drawable and simple_source is None:
                        simple_source = figure_source
                    continue
                parsed_source = figure_source
            figure_slot = slot.model_copy(update={"figure_source": parsed_source})
            question = checked(
                await self._generate_once(request, figure_slot, context), parsed_source
            )
            last_question = question
            if accepts_figure_question(question, parsed_source):
                used_chunk_ids.update(context.chunk_ids)
                return question
        if parsed_source is None and simple_source is not None:
            # No figure reached the level: keep the drawable one and tell the teacher.
            parsed_source = simple_source
            figure_slot = slot.model_copy(update={"figure_source": parsed_source})
            question = checked(
                await self._generate_once(request, figure_slot, context), parsed_source
            )
            last_question = question
            if accepts_figure_question(question, parsed_source):
                used_chunk_ids.update(context.chunk_ids)
                if FIGURE_BELOW_DIFFICULTY not in question.reject_reasons:
                    question.reject_reasons.append(FIGURE_BELOW_DIFFICULTY)
                return question
        if (
            last_question is not None
            and parsed_source is not None
            # A draft that failed verification (often a stem that contradicts its own
            # construction) is not published as text: the slot is generated again as text.
            and last_question.verification_status == VerificationStatus.PASSED
        ):
            used_chunk_ids.update(context.chunk_ids)
            demoted = demote_figure_question_to_text(last_question, parsed_source)
            if FIGURE_NOT_DRAWN not in demoted.reject_reasons:
                demoted.reject_reasons.append(FIGURE_NOT_DRAWN)
            return demoted
        if last_question is not None:
            logger.warning(
                "Figure draft dropped slot=%s family=%s verification=%s; "
                "regenerating the slot as text",
                slot.sequence,
                family.name,
                last_question.verification_status,
            )
        return None

    async def _finalize_figure_draft(
        self,
        request: TeacherRequest,
        slot: QuestionBlueprint,
        draft: (
            FigureMcqDraft
            | FigureMcqDraftWithSolution
            | FigureTrueFalseDraft
            | FigureTrueFalseDraftWithSolution
            | FigureEssayDraft
        ),
        context: GenerationContext,
    ) -> GeneratedItem:
        fields = draft.model_dump(exclude={"figure_source", "figure_ir"})
        if isinstance(draft, (FigureMcqDraft, FigureMcqDraftWithSolution)):
            mcq_draft = (
                McqDraftWithSolution.model_validate(fields)
                if isinstance(draft, FigureMcqDraftWithSolution)
                else McqDraft.model_validate(fields)
            )
            return await self._finalize_mcq(slot, mcq_draft, context)
        if isinstance(draft, (FigureTrueFalseDraft, FigureTrueFalseDraftWithSolution)):
            true_false_draft = (
                TrueFalseDraftWithSolution.model_validate(fields)
                if isinstance(draft, FigureTrueFalseDraftWithSolution)
                else TrueFalseDraft.model_validate(fields)
            )
            return await self._finalize_true_false(slot, true_false_draft, context)
        question = await self._generate_essay(
            request,
            slot,
            draft.stem,
            context.chunk_ids,
        )
        return self._apply_form_gate(question, context.source_problems)

    def _set_trace_phase(self, phase: str, sequence: int | None = None) -> None:
        llm = self._active_llm
        if isinstance(llm, TracingStructuredLLM):
            llm.phase = phase
            llm.sequence = sequence

    async def _generate_kind_batch(
        self,
        request: TeacherRequest,
        slots: list[QuestionBlueprint],
        contexts: dict[int, GenerationContext],
    ) -> dict[int, GeneratedItem]:
        include_solution = self._settings.assignment_generation_include_solution
        kind = slots[0].question_type
        by_sequence: dict[int, GeneratedItem] = {}
        self._set_trace_phase(f"batch_{kind.value}")

        if kind == QuestionKind.MCQ:
            mcq_drafts = await generate_mcq_batch(
                self._active_llm,
                slots,
                contexts,
                include_solution=include_solution,
            )
            for slot in slots:
                mcq_draft = mcq_drafts.get(slot.sequence)
                if mcq_draft is None:
                    continue
                context = contexts[slot.sequence]
                self._set_trace_phase("verify_mcq", slot.sequence)
                try:
                    by_sequence[slot.sequence] = await self._finalize_mcq(
                        slot, mcq_draft, context
                    )
                except Exception as error:
                    if not is_openai_prompt_rejected(error):
                        raise
                    logger.warning(
                        "OpenAI prompt rejected on MCQ review sequence=%s; "
                        "keeping draft: %s",
                        slot.sequence,
                        error,
                    )
                    by_sequence[slot.sequence] = _mcq_from_draft_needs_review(
                        slot, mcq_draft, context.chunk_ids, OPENAI_PROMPT_REJECTED
                    )
            return by_sequence

        if kind == QuestionKind.TRUE_FALSE:
            tf_drafts = await generate_true_false_batch(
                self._active_llm,
                slots,
                contexts,
                include_solution=include_solution,
            )
            for slot in slots:
                tf_draft = tf_drafts.get(slot.sequence)
                if tf_draft is None:
                    continue
                context = contexts[slot.sequence]
                self._set_trace_phase("verify_true_false", slot.sequence)
                try:
                    by_sequence[slot.sequence] = await self._finalize_true_false(
                        slot, tf_draft, context
                    )
                except Exception as error:
                    if not is_openai_prompt_rejected(error):
                        raise
                    logger.warning(
                        "OpenAI prompt rejected on TRUE_FALSE review sequence=%s; "
                        "keeping draft: %s",
                        slot.sequence,
                        error,
                    )
                    question = accept_true_false_unchecked(
                        slot, tf_draft, context.chunk_ids
                    )
                    by_sequence[slot.sequence] = question.model_copy(
                        update={
                            "verification_status": VerificationStatus.NEEDS_REVIEW,
                            "reject_reasons": [OPENAI_PROMPT_REJECTED],
                        }
                    )
            return by_sequence

        stems = await generate_essay_stem_batch(self._active_llm, slots, contexts)

        async def build_essay(slot: QuestionBlueprint) -> GeneratedEssay | None:
            draft = stems.get(slot.sequence)
            if draft is None:
                return None
            context = contexts[slot.sequence]
            self._set_trace_phase("rubric_essay", slot.sequence)
            try:
                essay = await self._generate_essay(
                    request,
                    slot,
                    draft.stem,
                    context.chunk_ids,
                )
            except Exception as error:
                if not is_openai_prompt_rejected(error):
                    raise
                logger.warning(
                    "OpenAI prompt rejected on essay sequence=%s; "
                    "keeping stem without rubric: %s",
                    slot.sequence,
                    error,
                )
                return unverified_essay(
                    slot,
                    draft.stem,
                    OPENAI_PROMPT_REJECTED,
                    context.chunk_ids,
                )
            return self._apply_form_gate(essay, context.source_problems)

        essays = await asyncio.gather(*(build_essay(slot) for slot in slots))
        for slot, essay in zip(slots, essays, strict=True):
            if essay is None:
                continue
            by_sequence[slot.sequence] = essay
        return by_sequence

    async def _repair_failed(
        self,
        request: TeacherRequest,
        slots: list[QuestionBlueprint],
        batch_questions: dict[int, GeneratedItem],
        used_chunk_ids: set[str],
        *,
        kept_questions: list[GeneratedItem],
    ) -> list[GeneratedItem]:
        max_retries = self._settings.assignment_generation_max_retries_per_question
        verifier_on = (
            self._settings.assignment_generation_enable_llm_verifier
            or self._settings.assignment_generation_enable_checker
        )
        repaired: list[GeneratedItem] = []
        for slot in slots:
            question = batch_questions.get(slot.sequence)
            needs_full = question is None
            needs_retry = (
                verifier_on
                and question is not None
                and question.verification_status != VerificationStatus.PASSED
                and _should_retry(question)
                and max_retries > 0
            )
            if not needs_full and not needs_retry:
                if question is None:
                    repaired.append(
                        _placeholder_question(slot, chunk_ids=list(used_chunk_ids))
                    )
                else:
                    repaired.append(question)
                continue

            context = await build_generation_context(
                self._retrieval,
                request,
                slot,
                exclude_chunk_ids=set(used_chunk_ids),
            )
            used_chunk_ids.update(context.chunk_ids)
            attempts = max_retries + 1 if needs_full else max_retries
            peers = [*kept_questions, *repaired]
            peers.extend(
                item
                for seq, item in batch_questions.items()
                if seq != slot.sequence
                and item.verification_status == VerificationStatus.PASSED
            )
            constraints = _build_retry_constraints(
                context,
                initial=question,
                peers=peers,
            )
            self._set_trace_phase("retry", slot.sequence)
            try:
                repaired.append(
                    await self._generate_with_retry(
                        request,
                        slot,
                        context,
                        attempts=attempts,
                        initial_best=question,
                        constraints=constraints,
                    )
                )
            except Exception as error:
                if not is_openai_prompt_rejected(error):
                    raise
                logger.warning(
                    "OpenAI prompt rejected during repair sequence=%s; "
                    "keeping best attempt: %s",
                    slot.sequence,
                    error,
                )
                if question is not None:
                    reasons = list(question.reject_reasons)
                    if OPENAI_PROMPT_REJECTED not in reasons:
                        reasons.append(OPENAI_PROMPT_REJECTED)
                    repaired.append(
                        question.model_copy(
                            update={
                                "verification_status": VerificationStatus.NEEDS_REVIEW,
                                "reject_reasons": reasons,
                            }
                        )
                    )
                else:
                    repaired.append(_placeholder_question(slot, context.chunk_ids))
        return repaired

    async def _generate_with_retry(
        self,
        request: TeacherRequest,
        blueprint: QuestionBlueprint,
        context: GenerationContext,
        *,
        attempts: int | None = None,
        initial_best: GeneratedItem | None = None,
        constraints: RetryConstraints | None = None,
    ) -> GeneratedItem:
        total_attempts = (
            attempts
            if attempts is not None
            else self._settings.assignment_generation_max_retries_per_question + 1
        )
        best = initial_best
        for _ in range(max(total_attempts, 0)):
            question = await self._generate_once(
                request, blueprint, context, constraints=constraints
            )
            question = _apply_pattern_lock(question, constraints)
            if question.verification_status == VerificationStatus.PASSED:
                return question
            if best is None or _is_better_attempt(question, best, constraints):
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
        *,
        constraints: RetryConstraints | None = None,
    ) -> GeneratedItem:
        include_solution = self._settings.assignment_generation_include_solution
        self._set_trace_phase("retry_generate", blueprint.sequence)
        if blueprint.question_type == QuestionKind.MCQ:
            mcq_draft = await generate_mcq_draft(
                self._active_llm,
                blueprint,
                context,
                include_solution=include_solution,
                constraints=constraints,
            )
            self._set_trace_phase("retry_verify_mcq", blueprint.sequence)
            return await self._finalize_mcq(blueprint, mcq_draft, context)
        if blueprint.question_type == QuestionKind.TRUE_FALSE:
            tf_draft = await generate_true_false_draft(
                self._active_llm,
                blueprint,
                context,
                include_solution=include_solution,
                constraints=constraints,
            )
            self._set_trace_phase("retry_verify_true_false", blueprint.sequence)
            return await self._finalize_true_false(blueprint, tf_draft, context)

        essay_draft = await generate_essay_stem(
            self._active_llm, blueprint, context, constraints=constraints
        )
        self._set_trace_phase("retry_rubric_essay", blueprint.sequence)
        question = await self._generate_essay(
            request,
            blueprint,
            essay_draft.stem,
            context.chunk_ids,
        )
        return self._apply_form_gate(question, context.source_problems)

    async def _finalize_mcq(
        self,
        blueprint: QuestionBlueprint,
        draft: McqDraft,
        context: GenerationContext,
    ) -> GeneratedMcq:
        llm_on = self._settings.assignment_generation_enable_llm_verifier
        sympy_on = self._settings.assignment_generation_enable_checker
        draft = _draft_with_figure_data(draft, blueprint)
        if llm_on or sympy_on:
            question = await verify_mcq_cascade(
                self._active_llm,
                blueprint,
                draft,
                context.chunk_ids,
                use_llm=llm_on,
                use_sympy=sympy_on,
            )
        else:
            question = accept_mcq_unchecked(blueprint, draft, context.chunk_ids)
        question = _attach_figure(question, blueprint)
        return self._apply_form_gate(question, context.source_problems)

    async def _finalize_true_false(
        self,
        blueprint: QuestionBlueprint,
        draft: TrueFalseDraft | TrueFalseDraftWithSolution,
        context: GenerationContext,
    ) -> GeneratedTrueFalse:
        llm_on = self._settings.assignment_generation_enable_llm_verifier
        sympy_on = self._settings.assignment_generation_enable_checker
        draft = _draft_with_figure_data(draft, blueprint)
        if llm_on or sympy_on:
            question = await verify_true_false_cascade(
                self._active_llm,
                blueprint,
                draft,
                context.chunk_ids,
                use_llm=llm_on,
                use_sympy=sympy_on,
            )
        else:
            question = accept_true_false_unchecked(blueprint, draft, context.chunk_ids)
        question = _attach_figure(question, blueprint)
        return self._apply_form_gate(question, context.source_problems)

    def _apply_form_gate(
        self,
        question: _TItem,
        source_problems: list[str],
    ) -> _TItem:
        question = cast(_TItem, repair_generated_item(question))
        quality_reasons = _form_reasons(question, source_problems)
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
        stem = strip_sequence_prefix(stem)
        if blueprint.figure_source:
            stem = with_figure_data(stem, blueprint.figure_source)
        question = await self._verify_essay(
            request,
            blueprint,
            stem,
            chunk_ids,
        )
        return _attach_figure(question, blueprint)

    async def _verify_essay(
        self,
        request: TeacherRequest,
        blueprint: QuestionBlueprint,
        stem: str,
        chunk_ids: list[str],
    ) -> GeneratedEssay:
        include_rubric = self._settings.assignment_generation_include_rubric
        try:
            if include_rubric:
                rubric = await self._rubric_generator.generate_rubric_for_question(
                    raw_problem=stem,
                    question_id=f"generated-{blueprint.sequence}",
                    subject=request.subject,
                    grade=request.grade,
                    topic=blueprint.topic,
                    lesson_context=request.lesson_context,
                    max_score=blueprint.score,
                    total_score=request.total_score,
                )
            else:
                rubric = await self._answer_without_rubric(blueprint, stem)
        except Exception as error:
            logger.warning(
                "Essay reference generation failed for sequence=%s: %s",
                blueprint.sequence,
                error,
            )
            return unverified_essay(
                blueprint,
                stem,
                str(error) or "reference generation failed",
                chunk_ids,
            )
        llm_on = self._settings.assignment_generation_enable_llm_verifier
        # The rule checker judges rubric checkpoints: nothing to check without a rubric.
        sympy_on = (
            self._settings.assignment_generation_enable_checker and include_rubric
        )
        used_ids = list(chunk_ids)
        rubric_chunk_id = rubric.matched_chunk_id
        if (
            rubric_chunk_id
            and rubric.similarity_score >= FULL_RAG_CONTEXT_MIN_SIMILARITY
            and rubric_chunk_id not in used_ids
        ):
            used_ids.append(rubric_chunk_id)
        if llm_on or sympy_on:
            return await verify_essay_cascade(
                self._active_llm,
                blueprint,
                stem,
                rubric,
                used_ids,
                use_llm=llm_on,
                use_sympy=sympy_on,
            )
        return accept_essay_unchecked(blueprint, stem, rubric, used_ids)

    async def _answer_without_rubric(
        self, blueprint: QuestionBlueprint, stem: str
    ) -> GeneratedRubricResult:
        """Reference holding only the final answer; the rubric is left to the teacher."""
        final_answer = await solve_essay(self._active_llm, stem)
        if not final_answer:
            raise ValueError("missing final answer")
        return GeneratedRubricResult(
            question_id=f"generated-{blueprint.sequence}",
            raw_problem=stem,
            solution_method=SolutionMethod(is_primary=True),
            final_answer=final_answer,
        )


def _without_figure(slot: QuestionBlueprint) -> QuestionBlueprint:
    return slot.model_copy(
        update={
            "visual_role": VisualRole.NONE,
            "visual_family": None,
            "figure_source": None,
            "requires_visual": False,
        }
    )


def _draft_with_figure_data(draft: _TDraft, blueprint: QuestionBlueprint) -> _TDraft:
    if not blueprint.figure_source:
        return draft
    return cast(
        _TDraft,
        draft.model_copy(
            update={"stem": with_figure_data(draft.stem, blueprint.figure_source)}
        ),
    )


def _attach_figure(question: _TItem, blueprint: QuestionBlueprint) -> _TItem:
    if not blueprint.figure_source:
        return question
    return cast(
        _TItem,
        question.model_copy(
            update={
                "stem": split_figure_data(question.stem),
                "figure_source": blueprint.figure_source,
                "visual_role": (
                    blueprint.visual_role
                    if blueprint.visual_role != VisualRole.NONE
                    else VisualRole.DATA
                ),
            }
        ),
    )


def _build_retry_constraints(
    context: GenerationContext,
    *,
    initial: GeneratedItem | None,
    peers: list[GeneratedItem],
) -> RetryConstraints:
    avoid = tuple(
        pattern_fingerprint(item.stem)
        for item in peers
        if pattern_fingerprint(item.stem)
    )
    preferred_stem = initial.stem if initial is not None else None
    locked_concept = pick_locked_concept(
        context.prompt_text,
        preferred_stem=preferred_stem,
        avoid_fingerprints=list(avoid),
    )
    locked_fingerprint = (
        pattern_fingerprint(preferred_stem)
        if preferred_stem
        else normalize_pattern_text(locked_concept)[:180]
    )
    reasons = tuple(initial.reject_reasons) if initial is not None else ()
    return RetryConstraints(
        locked_concept=locked_concept,
        locked_fingerprint=locked_fingerprint,
        avoid_patterns=avoid,
        prior_reject_reasons=reasons,
    )


def _apply_pattern_lock(
    question: GeneratedItem,
    constraints: RetryConstraints | None,
) -> GeneratedItem:
    """Flag only when the rewrite collapses onto another item's pattern."""
    if constraints is None or not constraints.avoid_patterns:
        return question
    actual = pattern_fingerprint(question.stem)
    if not actual:
        return question
    if any(
        fingerprints_similar(actual, avoided) for avoided in constraints.avoid_patterns
    ):
        question.verification_status = VerificationStatus.NEEDS_REVIEW
        if PATTERN_DRIFT not in question.reject_reasons:
            question.reject_reasons.append(PATTERN_DRIFT)
    return question


def _should_retry(question: GeneratedItem) -> bool:
    """Retry only form defects — review_and_fix already corrects math in one shot."""
    return any(reason in FORM_REASONS for reason in question.reject_reasons)


def _form_defect_count(question: GeneratedItem) -> int:
    return sum(1 for reason in question.reject_reasons if reason in FORM_REASONS)


def _is_better_attempt(
    candidate: GeneratedItem,
    current: GeneratedItem,
    constraints: RetryConstraints | None = None,
) -> bool:
    """Prefer a checked key, then fewer form defects, then avoid peer collapse."""
    candidate_key = _has_checked_key(candidate)
    current_key = _has_checked_key(current)
    if candidate_key != current_key:
        return candidate_key
    cand_defects = _form_defect_count(candidate)
    cur_defects = _form_defect_count(current)
    if cand_defects != cur_defects:
        return cand_defects < cur_defects
    if constraints is not None and constraints.avoid_patterns:
        cand_peer = _collapses_to_peer(candidate, constraints)
        cur_peer = _collapses_to_peer(current, constraints)
        if cand_peer != cur_peer:
            return not cand_peer
    if constraints is not None and constraints.locked_fingerprint:
        cand_ok = _matches_lock(candidate, constraints)
        cur_ok = _matches_lock(current, constraints)
        if cand_ok != cur_ok:
            return cand_ok
    return False


def _collapses_to_peer(question: GeneratedItem, constraints: RetryConstraints) -> bool:
    fingerprint = pattern_fingerprint(question.stem)
    if not fingerprint:
        return False
    return any(
        fingerprints_similar(fingerprint, avoided)
        for avoided in constraints.avoid_patterns
    )


def _matches_lock(question: GeneratedItem, constraints: RetryConstraints) -> bool:
    fingerprint = pattern_fingerprint(question.stem)
    if not fingerprint or not constraints.locked_fingerprint:
        return False
    return fingerprints_similar(fingerprint, constraints.locked_fingerprint)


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


def _mcq_from_draft_needs_review(
    blueprint: QuestionBlueprint,
    draft: McqDraft,
    chunk_ids: list[str],
    reason: str,
) -> GeneratedMcq:
    question = accept_mcq_unchecked(blueprint, draft, chunk_ids)
    return question.model_copy(
        update={
            "verification_status": VerificationStatus.NEEDS_REVIEW,
            "reject_reasons": [reason],
        }
    )


def _placeholder_question(
    blueprint: QuestionBlueprint,
    chunk_ids: list[str],
) -> GeneratedItem:
    """Minimal review item when generation was blocked by OpenAI policy."""
    stem = (
        f"(Chưa tạo được câu {blueprint.sequence} — OpenAI từ chối prompt. "
        "Giáo viên vui lòng viết lại hoặc tạo lại đề.)"
    )
    if blueprint.question_type == QuestionKind.MCQ:
        return GeneratedMcq(
            sequence=blueprint.sequence,
            stem=stem,
            choices=[
                McqChoice(label=label, content="(trống)")
                for label in ("A", "B", "C", "D")
            ],
            correct_labels=[],
            difficulty=blueprint.difficulty,
            score=blueprint.score,
            verification_status=VerificationStatus.NEEDS_REVIEW,
            reject_reasons=[OPENAI_PROMPT_REJECTED],
            retrieved_chunk_ids=list(chunk_ids),
        )
    if blueprint.question_type == QuestionKind.TRUE_FALSE:
        return GeneratedTrueFalse(
            sequence=blueprint.sequence,
            stem=stem,
            statements=[
                TrueFalseStatement(
                    id="s1", content="(trống)", is_correct=None, model_is_correct=None
                )
            ],
            difficulty=blueprint.difficulty,
            score=blueprint.score,
            verification_status=VerificationStatus.NEEDS_REVIEW,
            reject_reasons=[OPENAI_PROMPT_REJECTED],
            retrieved_chunk_ids=list(chunk_ids),
        )
    return unverified_essay(blueprint, stem, OPENAI_PROMPT_REJECTED, chunk_ids)
