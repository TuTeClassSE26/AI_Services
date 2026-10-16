"""Quadratic sign chart extracted from an explicit formula."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.stem_visual.templates.function_graph import (
    parse_function_graph_evidence,
)
from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus


@dataclass(frozen=True, slots=True)
class ParsedSignTableEvidence:
    """Parsed evidence for a quadratic sign table."""

    template_id: str = "quadratic_sign_table_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    coefficients: tuple[float, float, float] = (0.0, 0.0, 0.0)
    graph_requested: bool = False
    number_line_requested: bool = False
    detail_code: str | None = None
    reason: str | None = None


def parse_sign_table_evidence(stem: str) -> ParsedSignTableEvidence:
    """Parse quadratic sign table evidence from problem stem."""
    sign_requested = bool(
        re.search(
            r"bảng\s+xét\s+dấu|xét\s+dấu\s+(?:của\s+)?(?:tam\s+thức|hàm\s+số)",
            stem,
            re.I,
        )
    )
    graph_requested = bool(
        re.search(
            r"trục\s+đối\s+xứng|đỉnh\s+parabol|đỉnh\s+của\s+đồ\s+thị|đồ\s+thị\s+(?:hàm\s+số|y\s*=)|parabol",
            stem,
            re.I,
        )
    )
    number_line_requested = bool(
        re.search(r"trục\s+số|đường\s+biên|điểm\s+biên|miền\s+nghiệm", stem, re.I)
    )
    if not sign_requested:
        return ParsedSignTableEvidence()
    graph = parse_function_graph_evidence(stem)
    if (
        graph.match_status != TemplateMatchStatus.SUPPORTED
        or graph.function_type != "quadratic"
    ):
        return ParsedSignTableEvidence(
            detail_code="SIGN_TABLE_FORMULA_UNSUPPORTED",
            reason="An explicit quadratic formula is required",
        )
    return ParsedSignTableEvidence(
        match_status=TemplateMatchStatus.SUPPORTED,
        coefficients=(graph.a, graph.b, graph.c),
        graph_requested=graph_requested,
        number_line_requested=number_line_requested,
    )
