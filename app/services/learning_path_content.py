"""Write flashcards and session texts for a path the Backend already planned.

Design ("Backend làm toán, AI làm văn"):
- The Backend decides strategy, sessions, activities and picks quiz questions.
- This module only writes study text, one LLM call per lesson stage, plus one
  short teacher-facing rationale. Stages run concurrently and fail independently:
  a failed stage is simply missing from the result (Backend keeps its
  curriculum fallback cards).
- Guardrails in ``normalize_stage`` drop anything the LLM invents outside the
  knowledge nodes / session keys it was given.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

from app.core.exceptions import (
    ExternalServiceError,
    JobValidationError,
    PermanentJobError,
    RetryableJobError,
)
from app.schemas.learning_paths import (
    LearningPathContentRequest,
    LearningPathContentResult,
    LearningPathFlashcard,
    LearningPathSessionInput,
    LearningPathSessionText,
    LearningPathStageContent,
    LearningPathStageInput,
    RationaleDraft,
    StageDraft,
    StageStrategy,
)

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

MAX_CONCURRENT_STAGES = 4
MAX_CARD_TEXT = 600
MAX_SESSION_TITLE = 120
MAX_SESSION_GOAL = 300
MAX_RATIONALE = 1500

_LLM_ERRORS = (
    PermanentJobError,
    JobValidationError,
    RetryableJobError,
    ExternalServiceError,
)


class StructuredLLM(Protocol):
    """Subset of ``OpenAIClient`` used here (lets tests pass a fake)."""

    async def create_structured_completion(
        self,
        messages: list[dict[str, Any]],
        response_model: type[T],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> T:
        """Return a validated structured completion."""
        ...


_STRATEGY_STYLE: dict[StageStrategy, str] = {
    StageStrategy.REMEDIATE: (
        "Học sinh đang HỔNG NỀN ở bài này. Viết thật đơn giản, từng ý nhỏ. "
        "Mặt sau có ví dụ số cụ thể, dễ. Luôn điền commonMistake (lỗi hay gặp) và hint "
        "(gợi ý nhớ). Có thể viết 2 thẻ cho một kiến thức: thẻ khái niệm và thẻ ví dụ."
    ),
    StageStrategy.CONSOLIDATE: (
        "Học sinh đã nắm cơ bản, cần CỦNG CỐ và tránh sai. Mặt trước hỏi về cách làm "
        "hoặc điều kiện áp dụng; mặt sau nêu phương pháp ngắn gọn. Ưu tiên commonMistake."
    ),
    StageStrategy.EXTEND: (
        "Học sinh KHÁ/GIỎI ở bài này. Thẻ dạng tóm tắt công thức/mẹo giải nhanh, "
        "ví dụ ở mức vận dụng. Không cần hint."
    ),
    StageStrategy.FINAL_TEST: "",
}

_STAGE_SYSTEM = """Bạn là giáo viên Việt Nam soạn thẻ ghi nhớ (flashcard) và mô tả buổi học cho MỘT học sinh.

QUY TẮC BẮT BUỘC:
1. Chỉ viết về các kiến thức trong danh sách "knowledge" được cung cấp. Mỗi thẻ phải có knowledgeNodeId lấy ĐÚNG từ danh sách.
2. Bám "requirement" (yêu cầu cần đạt). Nếu requirement trống, viết ở mức sách giáo khoa của khối lớp đã cho. Không bịa định lý, công thức ngoài chương trình.
3. front: câu hỏi gợi nhớ ngắn (≤ 25 từ). back: câu trả lời ngắn (≤ 60 từ). Công thức toán dùng LaTeX trong $...$.
4. example / commonMistake / hint: tuỳ chọn, mỗi mục ≤ 40 từ.
5. Viết đúng số thẻ yêu cầu (flashcardCount) nếu đủ nội dung; ít hơn cũng được, không lặp ý.
6. sessions: với mỗi sessionKey được cung cấp, viết title (≤ 12 từ, hấp dẫn kiểu nhiệm vụ game) và goal (1 câu, xưng "em"). Không thêm sessionKey lạ.
7. Không nhắc điểm số, không nhận xét thái độ học sinh.
8. back phải trả lời ĐÚNG câu hỏi ở front và đúng với "name" của kiến thức đó; không đem công thức của kiến thức khác sang (ví dụ: hằng đẳng thức căn bậc hai của một bình phương là $\\sqrt{A^2} = |A|$, không phải $a^2 - b^2 = (a-b)(a+b)$). Trước khi trả về, tự đọc lại từng thẻ và sửa thẻ sai.
9. Trong JSON, mọi lệnh LaTeX phải viết với HAI dấu gạch chéo ngược (\\\\text, \\\\frac, \\\\sqrt), nếu không ký tự sẽ bị hỏng."""

_RATIONALE_SYSTEM = """Bạn giải thích ngắn cho GIÁO VIÊN vì sao lộ trình có cấu trúc như vậy.
Chỉ dùng dữ liệu trong input (chiến lược từng bài, tỉ lệ đầu vào nếu có). Không bịa số liệu, không tính toán lại.
REMEDIATE = lấp lỗ hổng, CONSOLIDATE = củng cố, EXTEND = nâng cao. Tối đa 4 câu, tiếng Việt."""


# A LaTeX command written with a single backslash in the LLM's JSON is decoded as a
# control character: "\text" becomes TAB + "ext", "\frac" FORMFEED + "rac", ... Whitespace
# folding then erases it and the card shows "$ ext{√}f(x)$". Put the backslash back first.
_LATEX_ESCAPES = (
    (re.compile(r"\t(?=(?:ext|imes|heta|an|riangle|au|op|ilde)\b)"), r"\\t"),
    (re.compile(r"\f(?=(?:rac|orall)\b)"), r"\\f"),
    (re.compile(r"\x08(?=(?:eta|ar|egin|ig|inom|oxed|ot|ullet)\b)"), r"\\b"),
    (re.compile(r"\r(?=(?:ight|ho|angle|m)\b)"), r"\\r"),
    (re.compile(r"\x0b(?=(?:ec|arepsilon|arphi)\b)"), r"\\v"),
    (re.compile(r"\n(?=(?:eq|abla|otin|ot|u|e|i)\b)"), r"\\n"),
)


def restore_latex_escapes(text: str) -> str:
    """Undo JSON-decoded LaTeX commands (``\\text`` read as TAB + ``ext``)."""
    for pattern, replacement in _LATEX_ESCAPES:
        text = pattern.sub(replacement, text)
    return text


def _clip(text: str | None, limit: int) -> str | None:
    if text is None:
        return None
    cleaned = " ".join(restore_latex_escapes(text).split())
    if not cleaned:
        return None
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 1].rstrip() + "…"


def normalize_stage(
    stage: LearningPathStageInput,
    sessions: list[LearningPathSessionInput],
    draft: StageDraft,
) -> tuple[LearningPathStageContent, list[LearningPathSessionText]]:
    """Drop cards on unknown nodes, duplicate fronts and unknown session keys; clip texts."""
    allowed_nodes = {k.node_id for k in stage.knowledge}
    allowed_sessions = {s.session_key for s in sessions}
    limit = stage.flashcard_count or len(stage.knowledge)

    cards: list[LearningPathFlashcard] = []
    seen_fronts: set[str] = set()
    for card in draft.flashcards:
        front = _clip(card.front, MAX_CARD_TEXT)
        back = _clip(card.back, MAX_CARD_TEXT)
        if card.knowledge_node_id not in allowed_nodes or not front or not back:
            continue
        key = front.casefold()
        if key in seen_fronts:
            continue
        seen_fronts.add(key)
        cards.append(
            LearningPathFlashcard(
                knowledge_node_id=card.knowledge_node_id,
                front=front,
                back=back,
                example=_clip(card.example, MAX_CARD_TEXT),
                common_mistake=_clip(card.common_mistake, MAX_CARD_TEXT),
                hint=_clip(card.hint, MAX_CARD_TEXT),
            )
        )
        if len(cards) >= limit:
            break

    texts: list[LearningPathSessionText] = []
    for text in draft.sessions:
        if text.session_key not in allowed_sessions:
            continue
        title = _clip(text.title, MAX_SESSION_TITLE)
        goal = _clip(text.goal, MAX_SESSION_GOAL)
        if title or goal:
            texts.append(
                LearningPathSessionText(
                    session_key=text.session_key, title=title, goal=goal
                )
            )

    return LearningPathStageContent(stage_key=stage.stage_key, flashcards=cards), texts


def _stage_prompt(
    request: LearningPathContentRequest,
    stage: LearningPathStageInput,
    sessions: list[LearningPathSessionInput],
) -> str:
    payload = {
        "subject": request.subject,
        "gradeLevel": request.grade_level,
        "lesson": stage.lesson_name,
        "chapter": stage.chapter_name,
        "strategy": stage.strategy.value,
        "flashcardCount": stage.flashcard_count,
        "knowledge": [
            {
                "knowledgeNodeId": str(k.node_id),
                "name": k.name,
                "requirement": k.requirement,
            }
            for k in stage.knowledge
        ],
        "sessions": [
            {
                "sessionKey": s.session_key,
                "order": s.order_index,
                "activities": s.activity_kinds,
            }
            for s in sessions
        ],
    }
    style = _STRATEGY_STYLE.get(stage.strategy, "")
    return f"Phong cách: {style}\n\nInput:\n{json.dumps(payload, ensure_ascii=False)}"


async def _generate_stage(
    client: StructuredLLM,
    request: LearningPathContentRequest,
    stage: LearningPathStageInput,
    sessions: list[LearningPathSessionInput],
    semaphore: asyncio.Semaphore,
) -> tuple[LearningPathStageContent, list[LearningPathSessionText]] | None:
    async with semaphore:
        try:
            draft = await client.create_structured_completion(
                messages=[
                    {"role": "system", "content": _STAGE_SYSTEM},
                    {
                        "role": "user",
                        "content": _stage_prompt(request, stage, sessions),
                    },
                ],
                response_model=StageDraft,
                temperature=0.3,
            )
        except _LLM_ERRORS as error:
            logger.warning("Learning path stage %s failed: %s", stage.stage_key, error)
            return None
    return normalize_stage(stage, sessions, draft)


async def _generate_rationale(
    client: StructuredLLM, request: LearningPathContentRequest
) -> str | None:
    payload = {
        "learnerTier": request.learner_tier,
        "goal": request.goal,
        "stages": [
            {
                "lesson": s.lesson_name,
                "strategy": s.strategy.value,
                "baselinePercent": s.baseline_percent,
            }
            for s in request.stages
        ],
    }
    try:
        draft = await client.create_structured_completion(
            messages=[
                {"role": "system", "content": _RATIONALE_SYSTEM},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            response_model=RationaleDraft,
            temperature=0.2,
        )
    except _LLM_ERRORS as error:
        logger.warning("Learning path rationale failed: %s", error)
        return None
    return _clip(draft.rationale, MAX_RATIONALE)


async def generate_learning_path_content(
    request: LearningPathContentRequest, client: StructuredLLM
) -> LearningPathContentResult:
    """Generate content for every lesson stage; raise only when everything failed."""
    stages = [
        s
        for s in request.stages
        if s.strategy != StageStrategy.FINAL_TEST and s.knowledge
    ]
    if not stages:
        return LearningPathContentResult()

    sessions_by_stage: dict[str, list[LearningPathSessionInput]] = {}
    for session in request.sessions:
        sessions_by_stage.setdefault(session.stage_key, []).append(session)

    semaphore = asyncio.Semaphore(MAX_CONCURRENT_STAGES)
    stage_results, rationale = await asyncio.gather(
        asyncio.gather(
            *(
                _generate_stage(
                    client,
                    request,
                    stage,
                    sessions_by_stage.get(stage.stage_key, []),
                    semaphore,
                )
                for stage in stages
            )
        ),
        _generate_rationale(client, request),
    )

    ok = [r for r in stage_results if r is not None]
    if not ok and rationale is None:
        raise ExternalServiceError(
            "Learning path content generation failed for every stage"
        )

    return LearningPathContentResult(
        rationale=rationale,
        stages=[content for content, _ in ok],
        sessions=[text for _, texts in ok for text in texts],
    )
