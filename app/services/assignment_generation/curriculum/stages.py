"""The shape of one curriculum stage, shared by the ``gradeNN`` data modules."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class KnowledgeScope:
    """One stage of the curriculum and what a figure at that stage may not use.

    Attributes:
        name: Stable identifier, e.g. ``grade9_circle``.
        allowed: Shown to the model: what the stage may use.
        later: Shown to the model: what belongs to later chapters.
        forbidden: (Vietnamese name, regex) of elements of later chapters, matched on the
            figure as words (a construction, or the summary of a figure description).
    """

    name: str
    allowed: str
    later: str
    forbidden: tuple[tuple[str, str], ...] = ()


# A folded (accent-free) regex on the chapter or topic name, and the stage it selects.
Stage = tuple[str, KnowledgeScope]
