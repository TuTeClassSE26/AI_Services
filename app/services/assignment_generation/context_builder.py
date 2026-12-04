"""Build generation context from retrieved rubrics, including sample problems."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from app.schemas.assignment_generation import QuestionBlueprint, TeacherRequest
from app.services.essay_grading.retrieval_service import (
    RetrievalResultItem,
    lesson_phrase_tokens,
    title_matches_requirement,
)
from app.services.essay_grading.rubric_generator import FULL_RAG_CONTEXT_MIN_SIMILARITY

logger = logging.getLogger(__name__)

_PROMPT_CHUNK_COUNT = 3
_CANDIDATE_POOL = 12


@dataclass(frozen=True, slots=True)
class GenerationContext:
    """Prompt material plus the sample problems kept only for the quality gate."""

    chunk_ids: list[str] = field(default_factory=list)
    prompt_text: str = ""
    source_problems: list[str] = field(default_factory=list)


async def build_generation_context(
    retrieval: object,
    request: TeacherRequest,
    blueprint: QuestionBlueprint,
    exclude_chunk_ids: set[str] | None = None,
) -> GenerationContext:
    """Retrieve lesson candidates, then fill from that chapter and elsewhere."""
    tokens = lesson_phrase_tokens(blueprint.topic)
    query = _query_text(request, blueprint)
    exam_chapters = _split_chapters(request.chapter)
    items: list[RetrievalResultItem] = []
    try:
        if len(tokens) >= 2:
            items = await _retrieve_chunks(
                retrieval,
                query,
                request,
                tokens,
                distinctive=True,
                top_k=_CANDIDATE_POOL,
            )
        if (
            len(
                _choose_generation_items(
                    items,
                    exclude_chunk_ids=exclude_chunk_ids,
                    match_tokens=tokens,
                    chapter_titles=exam_chapters,
                )
            )
            < _PROMPT_CHUNK_COUNT
        ):
            anchors = _lesson_chapter_titles(items, tokens) or exam_chapters
            if anchors:
                items = _merge_items(
                    items,
                    await _retrieve_chunks(
                        retrieval,
                        query,
                        request,
                        [],
                        distinctive=False,
                        top_k=_CANDIDATE_POOL,
                        chapter_titles=anchors,
                    ),
                )
            if (
                len(
                    _choose_generation_items(
                        items,
                        exclude_chunk_ids=exclude_chunk_ids,
                        match_tokens=tokens,
                        chapter_titles=exam_chapters,
                    )
                )
                < _PROMPT_CHUNK_COUNT
            ):
                items = _merge_items(
                    items,
                    await _retrieve_chunks(
                        retrieval,
                        query,
                        request,
                        [],
                        distinctive=False,
                        top_k=_CANDIDATE_POOL,
                    ),
                )
    except Exception:
        logger.warning(
            "Assignment generation retrieval failed for topic=%s",
            blueprint.topic,
            exc_info=True,
        )
        items = []
    return select_generation_context(
        items,
        exclude_chunk_ids=exclude_chunk_ids,
        match_tokens=tokens or None,
        chapter_titles=exam_chapters or None,
    )


def select_generation_context(
    items: list[RetrievalResultItem],
    *,
    exclude_chunk_ids: set[str] | None = None,
    match_tokens: list[str] | None = None,
    chapter_titles: list[str] | None = None,
) -> GenerationContext:
    """Keep at most three chunks: same lesson, then that chapter, then others.

    Same-lesson and same-chapter chunks stay even below the similarity floor.
    A chunk from another chapter still needs ``FULL_RAG_CONTEXT_MIN_SIMILARITY``.
    When the three groups do not fill three slots, the result is shorter.
    Within each group, distinct ``doc_id`` values come first. Checkpoint
    outcomes and the sample final answer stay out of the prompt.
    """
    chosen, pool_count, lesson_count, chapter_count, other_count = (
        _ranked_generation_items(
            items,
            exclude_chunk_ids=exclude_chunk_ids,
            match_tokens=match_tokens,
            chapter_titles=chapter_titles,
        )
    )
    logger.info(
        "Generation context ranked candidates=%d same_lesson=%d "
        "same_chapter=%d other_chapter=%d",
        pool_count,
        lesson_count,
        chapter_count,
        other_count,
    )

    lines: list[str] = []
    chunk_ids: list[str] = []
    for item in chosen:
        chunk_ids.append(item.chunk_id)
        lines.extend(_chunk_lines(item))

    source_problems = [
        item.payload.raw_problem.strip()
        for item in chosen
        if item.payload.raw_problem and item.payload.raw_problem.strip()
    ]
    return GenerationContext(
        chunk_ids=chunk_ids,
        prompt_text="\n".join(lines),
        source_problems=source_problems,
    )


def _choose_generation_items(
    items: list[RetrievalResultItem],
    *,
    exclude_chunk_ids: set[str] | None,
    match_tokens: list[str] | None,
    chapter_titles: list[str] | None,
) -> list[RetrievalResultItem]:
    chosen, _, _, _, _ = _ranked_generation_items(
        items,
        exclude_chunk_ids=exclude_chunk_ids,
        match_tokens=match_tokens,
        chapter_titles=chapter_titles,
    )
    return chosen


def _ranked_generation_items(
    items: list[RetrievalResultItem],
    *,
    exclude_chunk_ids: set[str] | None,
    match_tokens: list[str] | None,
    chapter_titles: list[str] | None,
) -> tuple[list[RetrievalResultItem], int, int, int, int]:
    tokens = match_tokens or []
    excluded = exclude_chunk_ids or set()
    seen: set[str] = set()
    pool: list[RetrievalResultItem] = []
    for item in items:
        if item.chunk_id in excluded or item.chunk_id in seen:
            continue
        seen.add(item.chunk_id)
        pool.append(item)

    same_lesson = [
        item
        for item in pool
        if title_matches_requirement(item.payload.topic, item.payload.sub_topic, tokens)
    ]
    lesson_chapters = _lesson_chapter_titles(items, tokens)
    anchor = {
        _chapter_key(title) for title in (lesson_chapters or chapter_titles or [])
    }
    lesson_ids = {item.chunk_id for item in same_lesson}
    same_chapter = [
        item
        for item in pool
        if item.chunk_id not in lesson_ids
        and _chapter_key(item.payload.topic) in anchor
    ]
    taken = lesson_ids | {item.chunk_id for item in same_chapter}
    others = [
        item
        for item in pool
        if item.chunk_id not in taken
        and item.final_score >= FULL_RAG_CONTEXT_MIN_SIMILARITY
    ]

    chosen: list[RetrievalResultItem] = []
    for group in (same_lesson, same_chapter, others):
        need = _PROMPT_CHUNK_COUNT - len(chosen)
        if need <= 0:
            break
        chosen.extend(_diversify_by_doc_id(group, need))
    return chosen, len(pool), len(same_lesson), len(same_chapter), len(others)


async def _retrieve_chunks(
    retrieval: object,
    query: str,
    request: TeacherRequest,
    tokens: list[str],
    *,
    distinctive: bool,
    top_k: int,
    chapter_titles: list[str] | None = None,
) -> list[RetrievalResultItem]:
    items = await retrieval.retrieve_reference_rubrics(  # type: ignore[attr-defined]
        query_text=query,
        subject=request.subject,
        grade=request.grade,
        topic_tokens=tokens or None,
        min_topic_hits=2 if distinctive else 1,
        whole_word_topic=distinctive,
        distinctive_subtopic=distinctive,
        chapter_titles=chapter_titles,
        top_k=top_k,
    )
    if not isinstance(items, list):
        return []
    return items


def _merge_items(
    base: list[RetrievalResultItem],
    extra: list[RetrievalResultItem],
) -> list[RetrievalResultItem]:
    seen = {item.chunk_id for item in base}
    return base + [item for item in extra if item.chunk_id not in seen]


def _lesson_chapter_titles(
    items: list[RetrievalResultItem],
    tokens: list[str],
) -> list[str]:
    titles: list[str] = []
    seen: set[str] = set()
    for item in items:
        if not title_matches_requirement(
            item.payload.topic, item.payload.sub_topic, tokens
        ):
            continue
        title = (item.payload.topic or "").strip()
        key = _chapter_key(title)
        if not key or key in seen:
            continue
        seen.add(key)
        titles.append(title)
    return titles


def _split_chapters(chapter: str | None) -> list[str]:
    return [part.strip() for part in (chapter or "").split(";") if part.strip()]


def _chapter_key(text: str | None) -> str:
    return (text or "").strip().casefold()


def _diversify_by_doc_id(
    items: list[RetrievalResultItem],
    limit: int,
) -> list[RetrievalResultItem]:
    first_pass: list[RetrievalResultItem] = []
    rest: list[RetrievalResultItem] = []
    seen_docs: set[str] = set()
    for item in items:
        doc_key = (item.doc_id or "").strip() or item.chunk_id
        if doc_key not in seen_docs:
            first_pass.append(item)
            seen_docs.add(doc_key)
        else:
            rest.append(item)
    return (first_pass + rest)[:limit]


def _query_text(request: TeacherRequest, blueprint: QuestionBlueprint) -> str:
    parts = [
        f"Môn: {request.subject}",
        f"Lớp {request.grade}",
        f"Chủ đề: {blueprint.topic}",
        f"Dạng câu: {blueprint.question_type.value}",
        f"Mức độ: {blueprint.difficulty.level_label()}",
    ]
    if request.chapter:
        parts.append(f"Chương: {request.chapter}")
    return ". ".join(parts)


def _chunk_lines(item: RetrievalResultItem) -> list[str]:
    payload = item.payload
    lines = [
        f"Chunk: {item.chunk_id}",
        f"Method: {payload.method_name or payload.method_id or item.chunk_id}",
    ]
    if payload.core_concept:
        lines.append(f"Concept: {payload.core_concept}")
    problem = (payload.raw_problem or "").strip()
    if problem:
        lines.append(f"Sample problem: {problem}")
    for key, text in payload.options.items():
        lines.append(f"Option {key}: {text}")
    for pitfall in payload.common_pitfalls:
        text = pitfall.strip()
        if text:
            lines.append(f"Common error: {text}")
            break
    return lines
