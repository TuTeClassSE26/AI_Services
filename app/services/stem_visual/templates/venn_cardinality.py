"""Two-set Venn scaffold with explicitly given cardinalities only."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .right_triangle import TemplateMatchStatus


@dataclass(frozen=True, slots=True)
class ParsedVennCardinalityEvidence:
    """Explicit cardinalities of a universe and two overlapping sets."""

    template_id: str = "venn_cardinality_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    counts: tuple[int, int, int, int] | None = None  # |U|, |A|, |B|, |A∩B|


def parse_venn_cardinality_evidence(stem: str) -> ParsedVennCardinalityEvidence:
    """Accept four explicit facts, reject inconsistent or incomplete counts."""
    clean = stem.replace("$", "").replace(r"\(", "").replace(r"\)", "")
    formal = [
        list(re.finditer(pattern, clean, re.I))
        for pattern in (
            r"\|\s*U\s*\|\s*=\s*(\d+)",
            r"\|\s*A\s*\|\s*=\s*(\d+)",
            r"\|\s*B\s*\|\s*=\s*(\d+)",
            r"\|\s*A\s*(?:∩|\\cap)\s*B\s*\|\s*=\s*(\d+)",
        )
    ]
    if any(formal):
        if not all(len(matches) == 1 for matches in formal):
            return ParsedVennCardinalityEvidence()
        values = tuple(int(matches[0][1]) for matches in formal)
    else:
        if not re.search(r"(?:sơ\s+đồ\s+venn|tập\s+hợp|câu\s+lạc\s+bộ)", clean, re.I):
            return ParsedVennCardinalityEvidence()
        natural = [
            re.search(pattern, clean, re.I)
            for pattern in (
                r"(?:lớp\s+có|tổng\s+cộng\s+có)\s*(\d+)\s*(?:học\s+sinh|phần\s+tử)",
                r"(\d+)\s*(?:học\s+sinh|phần\s+tử)\s*thuộc\s*A\b",
                r"(\d+)\s*(?:học\s+sinh|phần\s+tử)\s*thuộc\s*B\b",
                r"(\d+)\s*(?:học\s+sinh|phần\s+tử)\s*(?:tham\s+gia\s+cả\s+hai|thuộc\s+cả\s+hai|thuộc\s*A\s*(?:∩|\\cap)\s*B)",
            )
        ]
        if not all(natural):
            return ParsedVennCardinalityEvidence()
        values = tuple(int(item[1]) for item in natural if item)
    total, a, b, both = values
    if not (0 <= both <= min(a, b) and a + b - both <= total <= 10000):
        return ParsedVennCardinalityEvidence()
    return ParsedVennCardinalityEvidence(
        match_status=TemplateMatchStatus.SUPPORTED,
        counts=(total, a, b, both),
    )
