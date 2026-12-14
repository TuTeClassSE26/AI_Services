"""What a figure question may use: the chapter being tested and what was taught before it.

A harder figure grows by adding construction steps, but only steps the students have
learnt: in "Hệ thức lượng trong tam giác vuông" (grade 9, before circles) a hard figure
gets altitudes, projections and parallels, never a tangent; in "Đường tròn" it may use
the right-triangle relations taught earlier, but not inscribed quadrilaterals, which come
later. The rule is told to the model and every figure is also checked here.

The stages of each grade are data in ``gradeNN`` modules; this module only applies them.
"""

from __future__ import annotations

import re

from app.services.assignment_generation.curriculum import (
    grade09,
    grade10,
    grade11,
    grade12,
)
from app.services.assignment_generation.curriculum.stages import KnowledgeScope, Stage
from app.services.assignment_generation.text_fold import fold

__all__ = [
    "KnowledgeScope",
    "knowledge_scope",
    "scope_feedback",
    "scope_rule",
    "scope_violations",
]

# Grade -> stages in the order the chapter names are matched (most specific first).
_STAGES: dict[int, tuple[Stage, ...]] = {
    9: grade09.STAGES,
    10: grade10.STAGES,
    11: grade11.STAGES,
    12: grade12.STAGES,
}


def knowledge_scope(
    grade: int | None, chapter: str | None, topic: str | None = None
) -> KnowledgeScope | None:
    """Return the curriculum stage of the chapter being tested.

    Args:
        grade: School grade of the request.
        chapter: Chapter being tested; matched before the topic.
        topic: Topic of the slot, used when the chapter names no stage.

    Returns:
        The stage, or None when the grade has no stages or nothing matches.
    """
    stages = _STAGES.get(grade or 0, ())
    for text in (chapter, topic):
        folded = fold(text)
        if not folded:
            continue
        for pattern, scope in stages:
            if re.search(pattern, folded):
                return scope
    return None


def scope_rule(grade: int | None, chapter: str | None, topic: str | None = None) -> str:
    """Prompt text: use only this chapter and what was taught before it.

    Args:
        grade: School grade of the request.
        chapter: Chapter being tested.
        topic: Topic of the slot.

    Returns:
        One or three Vietnamese lines ending with a newline.
    """
    where = (chapter or topic or "").strip()
    scope = knowledge_scope(grade, chapter, topic)
    head = (
        "Phạm vi kiến thức: chỉ dùng kiến thức của chương đang kiểm tra"
        + (f" ({where})" if where else "")
        + " và các chương, lớp đã học trước đó; KHÔNG dùng kiến thức của chương học sau. "
        "Muốn tăng độ khó thì thêm bước dựng/bước suy luận bằng kiến thức trong phạm vi này, "
        "không thêm yếu tố của chương sau."
    )
    if scope is None:
        return head + "\n"
    focus = f"Trọng tâm: {scope.focus}.\n" if scope.focus else ""
    return f"{head}\nĐược dùng: {scope.allowed}.\nKhông dùng: {scope.later}.\n{focus}"


def scope_violations(
    figure_source: str, grade: int | None, chapter: str | None, topic: str | None = None
) -> list[str]:
    """Name the elements of later chapters that a figure uses.

    Args:
        figure_source: The figure as words (a construction or a description summary).
        grade: School grade of the request.
        chapter: Chapter being tested.
        topic: Topic of the slot.

    Returns:
        Vietnamese names of the forbidden elements found; empty when none.
    """
    scope = knowledge_scope(grade, chapter, topic)
    if scope is None or not scope.forbidden:
        return []
    return [
        name
        for name, pattern in scope.forbidden
        if re.search(pattern, figure_source or "", re.IGNORECASE)
    ]


def scope_feedback(
    figure_source: str, grade: int | None, chapter: str | None, topic: str | None = None
) -> str:
    """Explain why a figure leaves the chapter's knowledge.

    Args:
        figure_source: The figure as words.
        grade: School grade of the request.
        chapter: Chapter being tested.
        topic: Topic of the slot.

    Returns:
        A Vietnamese sentence for the model, or "" when the figure stays inside the scope.
    """
    found = scope_violations(figure_source, grade, chapter, topic)
    scope = knowledge_scope(grade, chapter, topic)
    if not found or scope is None:
        return ""
    return (
        f"Hình dùng kiến thức của chương học sau ({', '.join(found)}). Chỉ dùng: {scope.allowed}. "
        "Tăng độ khó bằng các bước dựng trong phạm vi này."
    )
