"""Explicit two or three set Venn diagrams with one selected region."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .right_triangle import TemplateMatchStatus


@dataclass(frozen=True, slots=True)
class ParsedVennEvidence:
    """Validated two or three set region request."""

    template_id: str = "venn_diagram_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    sets: tuple[str, ...] = ()
    region: str = ""


def parse_venn_evidence(stem: str) -> ParsedVennEvidence:
    """Require Venn diagram request and a bounded region expression."""
    clean = stem.replace("$", "").replace(r"\(", "").replace(r"\)", "")
    if not re.search(r"(?:sơ\s+đồ\s+)?venn", clean, re.I):
        return ParsedVennEvidence()
    count = re.search(r"\b([23]|hai|ba)\s+(?:tập\s+hợp|biến\s+cố)\b", clean, re.I)
    if count:
        n = 2 if count[1].lower() in ("2", "hai") else 3
        sets = ("A", "B") if n == 2 else ("A", "B", "C")
    else:
        if re.search(r"\bC\b", clean):
            sets = ("A", "B", "C")
        elif re.search(r"\bA\b", clean) and re.search(r"\bB\b", clean):
            sets = ("A", "B")
        elif re.search(r"\bE\b", clean) and re.search(r"\bF\b", clean):
            sets = ("A", "B")
        else:
            return ParsedVennEvidence()

    if re.search(r"chỉ\s+a\s+hoặc\s+chỉ\s+b", clean, re.I):
        expr = "(A-B)∪(B-A)"
    else:
        region_match = re.search(
            r"(?:tô|tô\s+màu|tô\s+đậm|minh\s+họa|biểu\s+diễn)\s+(?:vùng|miền|phần|biến\s+cố)?\s*"
            r"(?P<expr>[A-Za-z0-9()ᶜ'^\s∩∪−\\/+\-*]+)",
            clean,
            re.I,
        )
        if not region_match:
            return ParsedVennEvidence()
        raw_expr = region_match["expr"].strip()
        expr = re.sub(r"\s+", "", raw_expr.upper())
        expr = expr.replace(r"\CAP", "∩").replace(r"\CUP", "∪")
        expr = expr.replace(r"\SETMINUS", "-").replace(r"\BACKSLASH", "-")
        expr = expr.replace("−", "-")
        expr = expr.replace("E", "A").replace("F", "B")

    expr = expr.rstrip(".,; ")
    # Clean any trailing words that might have been captured
    expr = re.sub(r"[^ABC∩∪\-() 'ᶜ^].*$", "", expr)
    if not expr or not any(c in "ABC" for c in expr):
        return ParsedVennEvidence()
    return ParsedVennEvidence(
        match_status=TemplateMatchStatus.SUPPORTED,
        sets=sets,
        region=expr,
    )
