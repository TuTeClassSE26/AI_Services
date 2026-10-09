"""Build generation context from retrieved rubrics, including sample problems."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from app.schemas.assignment_generation import QuestionBlueprint, TeacherRequest
from app.services.essay_grading.retrieval_service import (
    RetrievalResultItem,
    tokenize_topic_filters,
)

logger = logging.getLogger(__name__)

_PROMPT_CHUNK_COUNT = 10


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
    """Retrieve at least ten chunks, then attach each one to the writer prompt."""
    query = _query_text(request, blueprint)
    try:
        tokens = tokenize_topic_filters(blueprint.topic) or []
        if len(tokens) > 1:
            per_token: list[list[RetrievalResultItem]] = []
            for token in tokens:
                per_token.append(await _retrieve_chunks(retrieval, query, request, token))
            items = _round_robin_merge(per_token)
        else:
            items = await _retrieve_chunks(retrieval, query, request, blueprint.topic)
        if blueprint.topic and len(items) < _PROMPT_CHUNK_COUNT:
            broader = await _retrieve_chunks(retrieval, query, request, None)
            items = _merge_chunks(items, broader)
    except Exception:
        logger.warning(
            "Assignment generation retrieval failed for topic=%s",
            blueprint.topic,
            exc_info=True,
        )
        items = []
    return select_generation_context(items, exclude_chunk_ids=exclude_chunk_ids)


def select_generation_context(
    items: list[RetrievalResultItem],
    *,
    exclude_chunk_ids: set[str] | None = None,
) -> GenerationContext:
    """Attach up to ten chunks. Unused chunks come first, then already used ones.

    Checkpoint outcomes and the sample final answer stay out of the prompt.
    Prefer distinct doc_id values so PARENT/CHILD duplicates do not fill the budget.
    """
    excluded = exclude_chunk_ids or set()
    unused = [item for item in items if item.chunk_id not in excluded]
    used = [item for item in items if item.chunk_id in excluded]
    chosen = _diversify_by_doc_id(unused + used, _PROMPT_CHUNK_COUNT)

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


async def _retrieve_chunks(
    retrieval: object,
    query: str,
    request: TeacherRequest,
    topic: str | None,
) -> list[RetrievalResultItem]:
    items = await retrieval.retrieve_reference_rubrics(  # type: ignore[attr-defined]
        query_text=query,
        subject=request.subject,
        grade=request.grade,
        topic=topic,
        top_k=_PROMPT_CHUNK_COUNT,
    )
    if not isinstance(items, list):
        return []
    return items


def _merge_chunks(
    primary: list[RetrievalResultItem],
    extra: list[RetrievalResultItem],
) -> list[RetrievalResultItem]:
    seen = {item.chunk_id for item in primary}
    merged = list(primary)
    for item in extra:
        if item.chunk_id in seen:
            continue
        merged.append(item)
        seen.add(item.chunk_id)
        if len(merged) >= _PROMPT_CHUNK_COUNT:
            break
    return merged


def _round_robin_merge(groups: list[list[RetrievalResultItem]]) -> list[RetrievalResultItem]:
    """Interleave per-topic hits so one theme cannot dominate the top_k list."""
    merged: list[RetrievalResultItem] = []
    seen: set[str] = set()
    index = 0
    while len(merged) < _PROMPT_CHUNK_COUNT:
        progressed = False
        for group in groups:
            if index >= len(group):
                continue
            item = group[index]
            progressed = True
            if item.chunk_id in seen:
                continue
            merged.append(item)
            seen.add(item.chunk_id)
            if len(merged) >= _PROMPT_CHUNK_COUNT:
                break
        if not progressed:
            break
        index += 1
    return merged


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
        f"Độ khó: {blueprint.difficulty.value}",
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
    for pitfall in payload.common_pitfalls:
        text = pitfall.strip()
        if text:
            lines.append(f"Common error: {text}")
            break
    return lines
