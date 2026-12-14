"""Deterministic assignment blueprint. The model does not allocate scores."""

from __future__ import annotations

from app.schemas.assignment_generation import (
    Difficulty,
    QuestionBlueprint,
    QuestionKind,
    TeacherRequest,
)
from app.services.assignment_generation.visual_affinity import (
    assign_visual_roles,
    spread_topics,
)


class BlueprintError(ValueError):
    """Raised when a teacher request cannot be turned into a score matrix."""


def build_blueprint(request: TeacherRequest) -> list[QuestionBlueprint]:
    """Split a teacher request into one slot per question.

    Question counts, difficulty counts, and scores are computed in code so the
    published matrix always matches ``question_count`` and ``total_score``.
    """
    distribution = request.question_distribution
    allocated = distribution.mcq + distribution.true_false + distribution.essay
    if allocated != request.question_count:
        raise BlueprintError("question distribution must add up to question_count")

    if request.question_plan:
        if len(request.question_plan) != request.question_count:
            raise BlueprintError("question plan length must equal question_count")
        scores = _allocate_scores(request.question_count, request.total_score)
        planned = [
            QuestionBlueprint(
                sequence=index + 1,
                question_type=item.question_type,
                topic=item.topic.strip(),
                difficulty=item.difficulty,
                score=scores[index],
                requires_visual=False,
                chapter=(item.chapter or "").strip() or None,
                lesson=(item.lesson or "").strip() or None,
            )
            for index, item in enumerate(request.question_plan)
        ]
        return assign_visual_roles(
            planned,
            request.subject,
            request.grade,
            chapter=request.chapter,
            teacher_choices={
                index + 1: item.requires_visual
                for index, item in enumerate(request.question_plan)
                if item.requires_visual is not None
            },
        )

    kinds = (
        [QuestionKind.MCQ] * distribution.mcq
        + [QuestionKind.TRUE_FALSE] * distribution.true_false
        + [QuestionKind.ESSAY] * distribution.essay
    )
    difficulties = _assign_difficulties(
        request.question_count,
        request.difficulty_distribution.easy,
        request.difficulty_distribution.medium,
        request.difficulty_distribution.hard,
    )
    scores = _allocate_scores(request.question_count, request.total_score)
    topics = [topic.strip() for topic in request.topics if topic.strip()]
    if not topics:
        raise BlueprintError("at least one topic is required")

    # Several chapters: the drawing chapters (plane geometry, graphs) take the hard and essay
    # slots of each round, so their questions carry hard figures instead of landing on easy MCQs.
    slot_topics = spread_topics(
        topics, kinds, difficulties, request.subject, request.grade, request.chapter
    )
    slots = [
        QuestionBlueprint(
            sequence=index + 1,
            question_type=kinds[index],
            topic=slot_topics[index],
            difficulty=difficulties[index],
            score=scores[index],
            requires_visual=False,
        )
        for index in range(request.question_count)
    ]
    return assign_visual_roles(
        slots, request.subject, request.grade, chapter=request.chapter
    )


def _assign_difficulties(
    count: int,
    easy: float,
    medium: float,
    hard: float,
) -> list[Difficulty]:
    weights = {
        Difficulty.EASY: easy,
        Difficulty.MEDIUM: medium,
        Difficulty.HARD: hard,
    }
    if abs(sum(weights.values()) - 1.0) > 1e-4:
        raise BlueprintError("difficulty distribution must sum to 1")
    counts = _largest_remainder(count, weights)
    ordered: list[Difficulty] = []
    for level in (Difficulty.EASY, Difficulty.MEDIUM, Difficulty.HARD):
        ordered.extend([level] * counts[level])
    return ordered


def _largest_remainder(
    total: int, weights: dict[Difficulty, float]
) -> dict[Difficulty, int]:
    raw = {key: total * weight for key, weight in weights.items()}
    floors = {key: int(value) for key, value in raw.items()}
    leftover = total - sum(floors.values())
    ranked = sorted(
        weights,
        key=lambda key: (raw[key] - floors[key], key.value),
        reverse=True,
    )
    for key in ranked:
        if leftover <= 0:
            break
        floors[key] += 1
        leftover -= 1
    return floors


def _allocate_scores(count: int, total_score: float) -> list[float]:
    """Split ``total_score`` into ``count`` parts that sum back exactly in cents."""
    cents_total = round(total_score * 100)
    if cents_total <= 0:
        raise BlueprintError("total_score must be positive")
    if cents_total < count:
        raise BlueprintError("total_score is too small to give every question a point")
    base, remainder = divmod(cents_total, count)
    return [(base + (1 if index < remainder else 0)) / 100 for index in range(count)]
