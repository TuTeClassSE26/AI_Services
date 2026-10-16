"""Pyramid diagrams for explicit midpoint and perpendicular givens."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .right_triangle import TemplateMatchStatus

_SHAPE = re.compile(r"hình\s+chóp\s+S\.(ABC|ABCD)\b", re.I)
_MIDPOINTS = re.compile(
    r"M\s*,\s*N\s+lần\s+lượt\s+là\s+trung\s+điểm\s+(?:của\s+)?"
    r"(?:các\s+)?cạnh\s+SA\s+và\s+SB",
    re.I,
)
_HEIGHT = re.compile(
    r"SA\s*(?:vuông\s+góc|\\perp)\s*(?:với\s+)?(?:mặt\s+phẳng\s*)?\(ABC\)", re.I
)
_RIGHT_BASE = re.compile(r"tam\s+giác\s+ABC\s+(?:là\s+)?vuông\s+tại\s+A", re.I)
_LENGTH = re.compile(r"\b(SA|AB)\s*=\s*(\d+(?:[.,]\d+)?)\s*(cm|mm|dm|m)?\b", re.I)


@dataclass(frozen=True, slots=True)
class ParsedSpatialRelationsEvidence:
    """Given geometry for a narrowly scoped 3D pyramid diagram."""

    template_id: str = "pyramid_relations_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    base: str = ""
    midpoints: bool = False
    height_sa: bool = False
    right_base_a: bool = False
    lengths: tuple[tuple[str, float, str], ...] = ()


def parse_spatial_relations_evidence(stem: str) -> ParsedSpatialRelationsEvidence:
    """Match explicit SA/SB midpoints or SA perpendicular to triangular base."""
    clean = re.split(
        r"(?i)\b(?:chứng\s+minh|hãy|tính|xác\s+định)\b|(?<!\w)[a-d]\)",
        stem.replace("$", ""),
        maxsplit=1,
    )[0]
    shape = _SHAPE.search(clean)
    if not shape:
        return ParsedSpatialRelationsEvidence()
    base = shape[1].upper()
    midpoints = bool(_MIDPOINTS.search(clean))
    height_sa = bool(_HEIGHT.search(clean))
    right_base_a = bool(_RIGHT_BASE.search(clean))
    if not (midpoints or height_sa or right_base_a):
        return ParsedSpatialRelationsEvidence()
    if base == "ABCD" and not midpoints:
        return ParsedSpatialRelationsEvidence()
    if base == "ABC" and midpoints and not height_sa:
        return ParsedSpatialRelationsEvidence()
    lengths = tuple(
        (match[1].upper(), float(match[2].replace(",", ".")), match[3] or "")
        for match in _LENGTH.finditer(clean)
    )
    if any(value <= 0 or value > 1000 for _, value, _ in lengths):
        return ParsedSpatialRelationsEvidence()
    return ParsedSpatialRelationsEvidence(
        match_status=TemplateMatchStatus.SUPPORTED,
        base=base,
        midpoints=midpoints,
        height_sa=height_sa,
        right_base_a=right_base_a,
        lengths=lengths,
    )
