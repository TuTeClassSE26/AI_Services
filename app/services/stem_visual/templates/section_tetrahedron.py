"""A verifiable triangular section through three apex-edge midpoints."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus

_TETRA = re.compile(r"(?:tứ\s+diện|hình\s+chóp)\s+([A-Z])\.?([A-Z]{3})", re.I)
_MIDPOINTS = re.compile(
    r"([A-Z])\s*,\s*([A-Z])\s*,\s*([A-Z])\s+lần\s+lượt\s+là\s+"
    r"trung\s+điểm\s+(?:của\s+)?([A-Z]{2})\s*,\s*([A-Z]{2})\s*,\s*([A-Z]{2})",
    re.I,
)


@dataclass(frozen=True, slots=True)
class ParsedSectionEvidence:
    """Parsed evidence for a triangular section of a tetrahedron."""

    template_id: str = "tetrahedron_section_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    vertices: tuple[str, str, str, str] = ("", "", "", "")
    midpoints: tuple[str, str, str] = ("", "", "")
    detail_code: str | None = None
    reason: str | None = None


def parse_tetrahedron_section_evidence(stem: str) -> ParsedSectionEvidence:
    """Parse tetrahedron section evidence with 3 midpoints from the problem stem."""
    if not re.search(r"thiết\s+diện|mặt\s+phẳng\s+qua", stem, re.I):
        return ParsedSectionEvidence()
    tetra, mids = _TETRA.search(stem), _MIDPOINTS.search(stem)
    if not tetra or not mids:
        return ParsedSectionEvidence()
    apex = tetra[1].upper()
    base_chars = tetra[2].upper()
    if len(base_chars) != 3:
        return ParsedSectionEvidence()
    base: tuple[str, str, str] = (base_chars[0], base_chars[1], base_chars[2])
    names: tuple[str, str, str] = (mids[1].upper(), mids[2].upper(), mids[3].upper())
    edges: tuple[str, str, str] = (mids[4].upper(), mids[5].upper(), mids[6].upper())
    if (
        len({apex, *base}) != 4
        or len(set(names)) != 3
        or any(
            set(edge) != {apex, vertex}
            for edge, vertex in zip(edges, base, strict=True)
        )
        or any(name in (apex, *base) for name in names)
    ):
        return ParsedSectionEvidence(
            match_status=TemplateMatchStatus.AMBIGUOUS,
            detail_code="SECTION_EDGE_BINDING_INVALID",
            reason="Midpoints must lie on three distinct edges from the apex",
        )
    return ParsedSectionEvidence(
        match_status=TemplateMatchStatus.SUPPORTED,
        vertices=(apex, base[0], base[1], base[2]),
        midpoints=names,
    )
