"""What a figure contains, counted the same way for the prompt and for the level gate.

Every family reduces its figure to ``FigureComplexity``: construction elements (``steps``)
and the distinct kinds among them. A plane construction counts its sentences and its
advanced element kinds (tangent, secant, altitude...); a figure drawn from a description
counts its auxiliary points, objects and sections. ``figure_quality_feedback`` compares the
count with ``levels.level_target`` and tells the model what is missing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.schemas.assignment_generation import Difficulty
from app.services.assignment_generation.figures.levels import (
    ELEMENT_HINTS,
    level_target,
)
from app.services.figure_ir.codec import decode
from app.services.figure_ir.models import (
    FigureIR,
    OxyFigure,
    OxyzFigure,
    RoundFigure,
    SolidFigure,
)
from app.services.stem_visual.templates.plane_construction import (
    parse_plane_construction_evidence,
)


@dataclass(frozen=True, slots=True)
class FigureComplexity:
    """How much construction a figure contains.

    Attributes:
        steps: Construction elements (sentences, auxiliary points, objects).
        kinds: Names of the distinct element kinds, in a stable order.
    """

    steps: int
    kinds: tuple[str, ...]


# Construction elements that make a figure demanding to reason about, by kind.
_ADVANCED_KINDS: tuple[tuple[str, str], ...] = (
    ("tiếp tuyến", r"tiếp\s+tuyến"),
    ("cát tuyến", r"cát\s+tuyến"),
    (
        "giao điểm với đường tròn",
        r"điểm\s+thứ\s+hai|cắt\s+(?:\(\s*[A-Z]|đường\s+tròn|nửa\s+đường\s+tròn)",
    ),
    ("đường cao, vuông góc", r"đường\s+cao|trực\s+tâm|vuông\s+góc|hình\s+chiếu"),
    ("nội tiếp, ngoại tiếp", r"nội\s+tiếp|ngoại\s+tiếp"),
    (
        "đường tròn phụ",
        r"vẽ\s+đường\s+tròn|đường\s+tròn\s+\(\s*[A-Z]\s*\)\s+đường\s+kính\s+[A-Z]{2}(?!\s*=)",
    ),
    ("đường kính", r"kẻ\s+đường\s+kính"),
    ("song song", r"song\s+song"),
    ("phân giác", r"phân\s+giác"),
    ("giao điểm của hai đường", r"giao\s+điểm|cắt\s+nhau\s+tại|cắt\s+[A-Z]{2}\s+tại"),
)


def _plane_complexity(figure_source: str) -> FigureComplexity | None:
    """Steps and advanced kinds of a plane construction, or None when it does not parse."""
    evidence = parse_plane_construction_evidence(figure_source)
    if not evidence.statements:
        return None
    kinds = tuple(
        name
        for name, pattern in _ADVANCED_KINDS
        if any(
            re.search(pattern, statement, re.IGNORECASE)
            for statement in evidence.statements
        )
    )
    return FigureComplexity(len(evidence.statements), kinds)


_SOLID_POINT_KINDS = {
    "midpoint": "trung điểm, điểm chia",
    "on_segment": "trung điểm, điểm chia",
    "centroid": "tâm, trọng tâm",
    "center": "tâm, trọng tâm",
    "foot": "hình chiếu vuông góc",
    "intersection": "giao điểm",
}


def _solid_complexity(figure: SolidFigure) -> FigureComplexity:
    kinds: list[str] = []
    for point in figure.points:
        kind = _SOLID_POINT_KINDS[point.kind]
        if kind not in kinds:
            kinds.append(kind)
    if figure.sections:
        kinds.append("thiết diện")
    # Joined segments count as steps (they are drawn and used) but are not a kind of
    # their own: drawing a line is no construction.
    steps = len(figure.points) + len(figure.sections) + min(len(figure.segments), 2)
    return FigureComplexity(steps, tuple(kinds))


def _coordinate_complexity(figure: OxyFigure | OxyzFigure) -> FigureComplexity:
    groups: list[tuple[str, int]] = [
        ("điểm", len(figure.points)),
        ("đa giác", len(figure.polygons)),
        ("vectơ", len(figure.vectors)),
        ("đường thẳng", len(figure.lines)),
    ]
    if isinstance(figure, OxyFigure):
        groups += [
            ("đường tròn", len(figure.circles)),
            ("đường conic", len(figure.conics)),
        ]
    else:
        groups += [("mặt phẳng", len(figure.planes)), ("mặt cầu", len(figure.spheres))]
    kinds = tuple(name for name, count in groups if count)
    return FigureComplexity(sum(count for _, count in groups), kinds)


def _round_complexity(figure: RoundFigure) -> FigureComplexity:
    kinds: list[str] = []
    steps = 0
    for body in figure.bodies:
        for segment in body.segments:
            steps += 1
            if segment.kind not in kinds:
                kinds.append(segment.kind)
        steps += len(body.collars)
        if body.collars and "collar" not in kinds:
            kinds.append("collar")
    return FigureComplexity(steps, tuple(kinds))


def _described_complexity(ir: FigureIR) -> FigureComplexity | None:
    body = ir.body()
    if isinstance(body, SolidFigure):
        return _solid_complexity(body)
    if isinstance(body, (OxyFigure, OxyzFigure)):
        return _coordinate_complexity(body)
    if isinstance(body, RoundFigure):
        return _round_complexity(body)
    return None


def figure_complexity(figure_source: str) -> FigureComplexity | None:
    """Count the construction of a figure of any family.

    Args:
        figure_source: A plane construction, or a figure source carrying a description.

    Returns:
        The count, or None when the figure is neither (a graph, a table, a template
        wording): such figures have no construction to count.
    """
    ir = decode(figure_source)
    if ir is not None:
        return _described_complexity(ir)
    return _plane_complexity(figure_source)


def figure_quality_feedback(
    figure_source: str,
    difficulty: Difficulty,
    family: str = "plane_geometry",
    grade: int | None = None,
) -> str:
    """Explain why a figure is too simple for its level.

    Args:
        figure_source: The figure of the slot.
        difficulty: Level of the slot.
        family: Figure family of the slot.
        grade: School grade of the request.

    Returns:
        A Vietnamese sentence for the model naming what is missing, or "" when the figure
        reaches the level (or the family/level has no target, or nothing can be counted).
    """
    target = level_target(family, difficulty, grade)
    if target is None:
        return ""
    complexity = figure_complexity(figure_source)
    if complexity is None:
        return ""
    if complexity.steps >= target.steps and len(complexity.kinds) >= target.kinds:
        return ""
    found = ", ".join(complexity.kinds) or "không có"
    unit = "bước dựng" if family == "plane_geometry" else "yếu tố"
    return (
        f"Hình chưa đủ độ khó cho mức {difficulty.level_label()}: có {complexity.steps} {unit} "
        f"(cần ít nhất {target.steps}) và {len(complexity.kinds)} loại yếu tố ({found}; cần ít "
        f"nhất {target.kinds}, ví dụ {ELEMENT_HINTS.get(family, 'các yếu tố phụ')})."
    )
