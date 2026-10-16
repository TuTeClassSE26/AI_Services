"""Conservative SGK-style line schematics without invented measurements."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus

_PATTERNS = (
    (
        "vector_parallelogram",
        r"(?:quy\s+tắc\s+hình\s+bình\s+hành|vect[oơ].{0,35}hình\s+bình\s+hành)",
    ),
    ("ladder", r"thang\s+tựa\s+tường"),
    ("shadow", r"(?:bóng\s+đổ|đo\s+chiều\s+cao|góc\s+nâng|góc\s+hạ)"),
    ("trapezoid", r"hình\s+thang"),
    ("parallelogram", r"hình\s+bình\s+hành"),
    ("rectangle", r"hình\s+chữ\s+nhật"),
    ("rhombus", r"hình\s+thoi"),
    ("square", r"hình\s+vuông"),
)


@dataclass(frozen=True, slots=True)
class ParsedSchematicEvidence:
    """Parsed evidence for a 2D line schematic geometry."""

    template_id: str = "schematic_geometry_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    kind: str = ""
    detail_code: str | None = None
    reason: str | None = None


def parse_schematic_evidence(stem: str) -> ParsedSchematicEvidence:
    """Parse qualitative or standard 2D schematic shape evidence from problem stem."""
    if re.search(
        r"hình\s+chóp|lăng\s+trụ|tứ\s+diện|\bOxyz\b|đường\s+tròn\s+lượng\s+giác",
        stem,
        re.I,
    ):
        return ParsedSchematicEvidence()
    for kind, pattern in _PATTERNS:
        if re.search(pattern, stem, re.I):
            return ParsedSchematicEvidence(
                match_status=TemplateMatchStatus.SUPPORTED,
                kind=kind,
            )
    return ParsedSchematicEvidence()


def schematic_geometry(
    kind: str,
) -> tuple[dict[str, tuple[float, float]], tuple[tuple[str, str], ...]]:
    """Generate predefined 2D canvas coordinates and edges for a schematic shape."""
    if kind == "ladder":
        return (
            {"A": (220, 470), "B": (560, 470), "C": (560, 170)},
            (("A", "B"), ("B", "C"), ("A", "C")),
        )
    if kind == "shadow":
        return (
            {"A": (230, 470), "B": (230, 170), "C": (580, 470)},
            (("A", "B"), ("A", "C"), ("B", "C")),
        )
    if kind == "trapezoid":
        pts = {"A": (300, 180), "B": (500, 180), "C": (610, 460), "D": (190, 460)}
    elif kind in ("parallelogram", "vector_parallelogram"):
        pts = {"A": (240, 190), "B": (520, 190), "C": (610, 460), "D": (330, 460)}
    elif kind == "rhombus":
        pts = {"A": (400, 150), "B": (590, 310), "C": (400, 470), "D": (210, 310)}
    elif kind == "square":
        pts = {"A": (250, 170), "B": (550, 170), "C": (550, 470), "D": (250, 470)}
    elif kind == "rectangle":
        pts = {"A": (210, 210), "B": (590, 210), "C": (590, 430), "D": (210, 430)}
    else:
        raise ValueError(f"Unknown schematic kind: {kind}")
    edges: tuple[tuple[str, str], ...] = (
        ("A", "B"),
        ("B", "C"),
        ("C", "D"),
        ("D", "A"),
    )
    if kind == "vector_parallelogram":
        edges = edges + (("A", "C"),)
    float_pts: dict[str, tuple[float, float]] = {
        k: (float(x), float(y)) for k, (x, y) in pts.items()
    }
    return float_pts, edges
