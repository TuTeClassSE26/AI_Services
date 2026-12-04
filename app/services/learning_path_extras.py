"""Hints and gap-fill questions for learning paths.

Hints: one LLM call per batch of questions; the correct answer is sent so the
model can avoid it, and ``normalize_hints`` drops any hint that still quotes it.

Questions: NO new generator. Each slot becomes a ``TeacherRequest`` (MCQ only,
one difficulty) for the existing assignment generation pipeline, which already
does RAG, solving and verification. Only questions with verification status
``passed`` are returned (see ``accept_question``).
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Protocol

from app.core.exceptions import (
    ExternalServiceError,
    JobValidationError,
    PermanentJobError,
    RetryableJobError,
)
from app.schemas.assignment_generation import (
    AssignmentGenerationResult,
    Difficulty,
    DifficultyDistribution,
    GeneratedMcq,
    PlannedQuestion,
    QuestionDistribution,
    QuestionKind,
    TeacherRequest,
    VerificationStatus,
)
from app.schemas.learning_paths import (
    CognitiveLevelName,
    GeneratedChoice,
    HintBatchDraft,
    HintItem,
    HintQuestion,
    LearningPathGeneratedQuestion,
    LearningPathHintRequest,
    LearningPathHintResult,
    LearningPathQuestionRequest,
    LearningPathQuestionResult,
    QuestionSlot,
    QuestionSlotResult,
    QuestionTarget,
)
from app.services.learning_path_content import StructuredLLM

logger = logging.getLogger(__name__)

HINT_BATCH_SIZE = 10
MAX_HINT_LENGTH = 300
MAX_CONCURRENT_HINT_BATCHES = 3
MAX_CONCURRENT_SLOTS = 2

_LLM_ERRORS = (
    PermanentJobError,
    JobValidationError,
    RetryableJobError,
    ExternalServiceError,
)

_LEVEL_TO_DIFFICULTY = {
    CognitiveLevelName.RECOGNIZE: Difficulty.EASY,
    CognitiveLevelName.UNDERSTAND: Difficulty.MEDIUM,
    CognitiveLevelName.APPLY: Difficulty.HARD,
    CognitiveLevelName.APPLY_HIGH: Difficulty.VERY_HARD,
}

_HINT_SYSTEM = """Bạn là giáo viên viết GỢI Ý TỪNG BƯỚC cho câu hỏi trắc nghiệm của học sinh.

QUY TẮC:
1. Với mỗi questionKey, viết đúng hintCount gợi ý, từ nhẹ đến rõ hơn (gợi ý 1: nhớ lại kiến thức/công thức; gợi ý 2: bước làm đầu tiên; gợi ý 3: bước gần cuối).
2. TUYỆT ĐỐI KHÔNG nêu đáp án, không nêu nội dung phương án đúng (correctOptions), không nói "chọn A/B/C/D", không loại trừ phương án.
3. Mỗi gợi ý ≤ 40 từ, xưng "em", công thức dùng LaTeX trong $...$.
4. Chỉ trả về questionKey có trong input."""


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def _clip(text: str, limit: int) -> str:
    cleaned = " ".join(text.split())
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 1].rstrip() + "…"


# ── Hints ────────────────────────────────────────────────────────────────────


def normalize_hints(question: HintQuestion, hints: list[str]) -> list[str]:
    """Keep non-empty, unique hints that do not quote a correct option."""
    answers = [_normalize(a) for a in question.correct_options if len(a.strip()) >= 3]
    kept: list[str] = []
    seen: set[str] = set()
    for hint in hints:
        text = _clip(hint, MAX_HINT_LENGTH)
        key = _normalize(text)
        if not key or key in seen or any(a in key for a in answers):
            continue
        seen.add(key)
        kept.append(text)
        if len(kept) >= question.hint_count:
            break
    return kept


async def _hint_batch(
    client: StructuredLLM,
    request: LearningPathHintRequest,
    batch: list[HintQuestion],
    semaphore: asyncio.Semaphore,
) -> list[HintItem] | None:
    payload = {
        "subject": request.subject,
        "gradeLevel": request.grade_level,
        "questions": [
            {
                "questionKey": q.question_key,
                "lesson": q.lesson_name,
                "level": q.level,
                "content": q.content[:2000],
                "options": q.options,
                "correctOptions": q.correct_options,
                "hintCount": q.hint_count,
            }
            for q in batch
        ],
    }
    async with semaphore:
        try:
            draft = await client.create_structured_completion(
                messages=[
                    {"role": "system", "content": _HINT_SYSTEM},
                    {
                        "role": "user",
                        "content": json.dumps(payload, ensure_ascii=False),
                    },
                ],
                response_model=HintBatchDraft,
                temperature=0.2,
            )
        except _LLM_ERRORS as error:
            logger.warning("Learning path hint batch failed: %s", error)
            return None

    by_key = {q.question_key: q for q in batch}
    items: list[HintItem] = []
    for item in draft.items:
        question = by_key.get(item.question_key)
        if question is None:
            continue
        hints = normalize_hints(question, item.hints)
        if hints:
            items.append(HintItem(question_key=item.question_key, hints=hints))
    return items


async def generate_hints(
    request: LearningPathHintRequest, client: StructuredLLM
) -> LearningPathHintResult:
    """Generate hints for every question; raise only when every batch failed."""
    if not request.questions:
        return LearningPathHintResult()
    batches = [
        request.questions[i : i + HINT_BATCH_SIZE]
        for i in range(0, len(request.questions), HINT_BATCH_SIZE)
    ]
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_HINT_BATCHES)
    results = await asyncio.gather(
        *(_hint_batch(client, request, batch, semaphore) for batch in batches)
    )
    ok = [r for r in results if r is not None]
    if not ok:
        raise ExternalServiceError("Hint generation failed for every batch")
    return LearningPathHintResult(items=[item for batch in ok for item in batch])


# ── Gap-fill questions ──────────────────────────────────────────────────────


class QuestionPipeline(Protocol):
    """Subset of ``AssignmentGenerationPipeline`` used here."""

    async def run(self, request: TeacherRequest) -> AssignmentGenerationResult:
        """Generate and verify questions for a teacher request."""
        ...


def build_teacher_request(
    subject: str, grade: int, slot: QuestionSlot
) -> TeacherRequest:
    """One MCQ per target, all at the slot difficulty, in target order."""
    difficulty = _LEVEL_TO_DIFFICULTY[slot.level]
    count = len(slot.targets)
    topics = list(dict.fromkeys(t.knowledge_name for t in slot.targets))
    return TeacherRequest(
        subject=subject,
        grade=grade,
        chapter=slot.chapter_name,
        topics=topics,
        question_count=count,
        question_distribution=QuestionDistribution(mcq=count, true_false=0, essay=0),
        difficulty_distribution=DifficultyDistribution(
            easy=1.0 if difficulty == Difficulty.EASY else 0.0,
            medium=1.0 if difficulty == Difficulty.MEDIUM else 0.0,
            # The distribution only knows three levels; the plan below carries Vận dụng cao itself.
            hard=1.0 if difficulty in (Difficulty.HARD, Difficulty.VERY_HARD) else 0.0,
        ),
        total_score=float(count),
        question_plan=[
            PlannedQuestion(
                topic=t.knowledge_name,
                question_type=QuestionKind.MCQ,
                difficulty=difficulty,
            )
            for t in slot.targets
        ],
    )


def accept_question(
    question: object, targets: list[QuestionTarget]
) -> LearningPathGeneratedQuestion | None:
    """Only verified MCQs with a consistent answer key; bound to the target of its sequence."""
    if not isinstance(question, GeneratedMcq):
        return None
    if question.verification_status != VerificationStatus.PASSED:
        return None
    if not 1 <= question.sequence <= len(targets):
        return None
    labels = [c.label.strip().upper() for c in question.choices]
    correct = [label.strip().upper() for label in question.correct_labels]
    if len(question.choices) < 2 or len(set(labels)) != len(labels):
        return None
    if not correct or not set(correct).issubset(labels):
        return None
    target = targets[question.sequence - 1]
    return LearningPathGeneratedQuestion(
        knowledge_node_id=target.knowledge_node_id,
        stem=question.stem,
        choices=[
            GeneratedChoice(label=label, content=c.content)
            for label, c in zip(labels, question.choices, strict=True)
        ],
        correct_labels=correct,
        solution=question.solution or None,
    )


async def _generate_slot(
    pipeline: QuestionPipeline,
    request: LearningPathQuestionRequest,
    slot: QuestionSlot,
    semaphore: asyncio.Semaphore,
) -> QuestionSlotResult | None:
    async with semaphore:
        try:
            result = await pipeline.run(
                build_teacher_request(request.subject, request.grade, slot)
            )
        except Exception as error:  # noqa: BLE001 - one slot must not fail the batch
            logger.warning(
                "Learning path question slot %s failed: %s", slot.slot_key, error
            )
            return None
    accepted = [
        q
        for q in (accept_question(item, slot.targets) for item in result.questions)
        if q
    ]
    return QuestionSlotResult(slot_key=slot.slot_key, questions=accepted)


async def generate_questions(
    request: LearningPathQuestionRequest, pipeline: QuestionPipeline
) -> LearningPathQuestionResult:
    """Run the verified generation pipeline per slot; raise only when every slot failed."""
    if not request.slots:
        return LearningPathQuestionResult()
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_SLOTS)
    results = await asyncio.gather(
        *(_generate_slot(pipeline, request, slot, semaphore) for slot in request.slots)
    )
    ok = [r for r in results if r is not None]
    if not ok:
        raise ExternalServiceError("Question generation failed for every slot")
    return LearningPathQuestionResult(slots=ok)
