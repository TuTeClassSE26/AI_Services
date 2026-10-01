"""Build generation context from retrieved rubrics without copying sample problems."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from app.schemas.assignment_generation import QuestionBlueprint, TeacherRequest
from app.services.essay_grading.retrieval_service import RetrievalResultItem

logger = logging.getLogger(__name__)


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
    """Retrieve reference rubrics and keep method, concept, and error text only."""
    query = _query_text(request, blueprint)
    try:
        items = await retrieval.retrieve_reference_rubrics(  # type: ignore[attr-defined]
            query_text=query,
            subject=request.subject,
            grade=request.grade,
            topic=blueprint.topic,
            top_k=5,
        )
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
    """Pick at most two distinct methods and one common error.

    ``raw_problem`` and checkpoint outcomes stay out of the prompt. Chunk ids
    already used by another question in the same paper are skipped.
    """
    excluded = exclude_chunk_ids or set()
    available = [item for item in items if item.chunk_id not in excluded]
    methods = _distinct_methods(available)
    chosen = methods[:2]
    error_line, error_chunk_id = _first_common_error(available, chosen)

    lines: list[str] = []
    chunk_ids: list[str] = []
    for index, item in enumerate(chosen, start=1):
        chunk_ids.append(item.chunk_id)
        label = "Method" if index == 1 else "Alternate method"
        lines.extend(_method_lines(item, label))
    if error_line:
        if error_chunk_id and error_chunk_id not in chunk_ids:
            chunk_ids.append(error_chunk_id)
        lines.append(f"Common error: {error_line}")

    source_problems = [
        item.payload.raw_problem.strip()
        for item in available
        if item.payload.raw_problem and item.payload.raw_problem.strip()
    ]
    return GenerationContext(
        chunk_ids=chunk_ids,
        prompt_text="\n".join(lines),
        source_problems=source_problems,
    )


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


def _distinct_methods(items: list[RetrievalResultItem]) -> list[RetrievalResultItem]:
    preferred = [
        item
        for item in items
        if item.chunk_type == "CHILD_METHOD" or item.payload.method_id
    ]
    pool = preferred or list(items)
    chosen: list[RetrievalResultItem] = []
    seen: set[str] = set()
    for item in pool:
        key = item.payload.method_id or item.chunk_id
        if key in seen:
            continue
        seen.add(key)
        chosen.append(item)
    return chosen


def _first_common_error(
    items: list[RetrievalResultItem],
    chosen_methods: list[RetrievalResultItem],
) -> tuple[str | None, str | None]:
    ordered = [*chosen_methods, *[item for item in items if item not in chosen_methods]]
    for item in ordered:
        for pitfall in item.payload.common_pitfalls:
            text = pitfall.strip()
            if text:
                return text, item.chunk_id
    return None, None


def _method_lines(item: RetrievalResultItem, label: str) -> list[str]:
    payload = item.payload
    lines = [f"{label}: {payload.method_name or payload.method_id or item.chunk_id}"]
    if payload.core_concept:
        lines.append(f"Concept: {payload.core_concept}")
    return lines
