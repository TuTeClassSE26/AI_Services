"""Variation Table (Bảng biến thiên) Template Definition for STEM Visual Generation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from app.services.stem_visual.templates.function_graph import (
    parse_function_graph_evidence,
)
from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus

VARIATION_TABLE_KEYWORDS: Final[list[str]] = [
    r"bảng\s+biến\s+thiên",
    r"chiều\s+biến\s+thiên",
    r"khoảng\s+(?:đồng|nghịch)\s+biến",
]


@dataclass(frozen=True, slots=True)
class VariationColumn:
    """A column in the variation table corresponding to an x critical point or interval."""

    x_val: str  # "-inf", "x0", "+inf"
    y_prime_val: str  # "+", "-", "0", "||"
    y_val: str  # "-inf", "y0", "+inf"
    arrow_direction: str | None = None  # "up", "down", None


@dataclass(frozen=True, slots=True)
class ParsedVariationTableEvidence:
    """Structured evidence extracted from stem for variation table visual."""

    template_id: str = "variation_table_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    title: str = "Bảng biến thiên"
    columns: tuple[VariationColumn, ...] = ()
    unknown_target: str = ""
    detail_code: str | None = None
    reason: str = ""
    evidence_spans: tuple[tuple[int, int], ...] = ()


def parse_variation_table_evidence(stem: str) -> ParsedVariationTableEvidence:
    """Parse question stem against variation_table_v1 template grammar."""
    clean_stem = stem.replace("$", "")

    # Check for keywords
    matched_keyword = None
    span = (0, 0)
    for kw in VARIATION_TABLE_KEYWORDS:
        m = re.search(kw, clean_stem, re.IGNORECASE)
        if m:
            matched_keyword = m.group(0)
            span = m.span()
            break

    if not matched_keyword:
        return ParsedVariationTableEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="UNSUPPORTED_VISUAL_SCOPE",
            reason="Question stem does not mention variation table keywords",
        )

    # If stem has a function formula (e.g. Parabola y = ax^2 + bx + c or y = ax + b)
    func_ev = parse_function_graph_evidence(stem)
    if (
        func_ev.match_status == TemplateMatchStatus.SUPPORTED
        and func_ev.function_type == "quadratic"
    ):
        # Quadratic variation table
        a = func_ev.a
        x_v, y_v = func_ev.vertex if func_ev.vertex else (0.0, 0.0)
        x_str = f"{int(x_v) if x_v.is_integer() else x_v}"
        y_str = f"{int(y_v) if y_v.is_integer() else y_v}"

        if a > 0:
            # U-shape: decreases to vertex, then increases
            cols = (
                VariationColumn(
                    x_val="-\\infty",
                    y_prime_val="-",
                    y_val="+\\infty",
                    arrow_direction="down",
                ),
                VariationColumn(
                    x_val=x_str, y_prime_val="0", y_val=y_str, arrow_direction=None
                ),
                VariationColumn(
                    x_val="+\\infty",
                    y_prime_val="+",
                    y_val="+\\infty",
                    arrow_direction="up",
                ),
            )
        else:
            # Inverted U: increases to vertex, then decreases
            cols = (
                VariationColumn(
                    x_val="-\\infty",
                    y_prime_val="+",
                    y_val="-\\infty",
                    arrow_direction="up",
                ),
                VariationColumn(
                    x_val=x_str, y_prime_val="0", y_val=y_str, arrow_direction=None
                ),
                VariationColumn(
                    x_val="+\\infty",
                    y_prime_val="-",
                    y_val="-\\infty",
                    arrow_direction="down",
                ),
            )

        return ParsedVariationTableEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            title="Bảng biến thiên",
            columns=cols,
            evidence_spans=(span,),
        )

    return ParsedVariationTableEvidence(
        match_status=TemplateMatchStatus.UNSUPPORTED,
        detail_code="UNSUPPORTED_VISUAL_SCOPE",
        reason="Question stem does not contain a supported function formula for variation table",
    )
