"""Single linear inequality in Oxy for a deterministic hatched half-plane."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus

_INEQUALITY = re.compile(
    r"(?P<a>[+-]?(?:\d+(?:[.,]\d+)?)?)\s*x\s*"
    r"(?P<b>[+-]\s*(?:\d+(?:[.,]\d+)?)?)\s*y\s*"
    r"(?P<op><=|>=|≤|≥|<|>)\s*(?P<c>[+-]?\d+(?:[.,]\d+)?)",
    re.I,
)


@dataclass(frozen=True, slots=True)
class ParsedLinearRegionEvidence:
    """Parsed evidence for a single 2D linear inequality region."""

    template_id: str = "linear_region_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    a: float = 0.0
    b: float = 0.0
    c: float = 0.0
    operator: str = ""
    detail_code: str | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class ParsedLinearSystemEvidence:
    """Parsed evidence for a system of 2D linear inequalities."""

    template_id: str = "linear_system_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    inequalities: tuple[tuple[float, float, float, str], ...] = ()
    detail_code: str | None = None
    reason: str | None = None


def _coefficient(raw: str) -> float:
    clean = raw.replace(" ", "").replace(",", ".")
    if clean in ("", "+"):
        return 1.0
    if clean == "-":
        return -1.0
    return float(clean)


def parse_linear_region_evidence(stem: str) -> ParsedLinearRegionEvidence:
    """Parse single linear inequality region evidence from problem stem."""
    if not re.search(
        r"miền\s+nghiệm|bất\s+phương\s+trình|nửa\s+mặt\s+phẳng", stem, re.I
    ):
        return ParsedLinearRegionEvidence()
    normalized = stem.replace("$", "").replace(r"\leq", "≤").replace(r"\le", "≤")
    normalized = normalized.replace(r"\geq", "≥").replace(r"\ge", "≥")
    matches = list(_INEQUALITY.finditer(normalized))
    if len(matches) != 1:
        return ParsedLinearRegionEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="REGION_SYSTEM_UNSUPPORTED",
            reason="A single explicit linear inequality is required",
        )
    match = matches[0]
    a, b = _coefficient(match["a"]), _coefficient(match["b"])
    if a == 0 and b == 0:
        return ParsedLinearRegionEvidence(
            match_status=TemplateMatchStatus.INVALID,
            detail_code="DEGENERATE_REGION_BOUNDARY",
            reason="Both boundary coefficients are zero",
        )
    return ParsedLinearRegionEvidence(
        match_status=TemplateMatchStatus.SUPPORTED,
        a=a,
        b=b,
        c=float(match["c"].replace(",", ".")),
        operator=match["op"],
    )


def parse_linear_system_evidence(stem: str) -> ParsedLinearSystemEvidence:
    """Parse linear system inequalities evidence from problem stem."""
    if not re.search(r"hệ\s+bất\s+phương\s+trình|\\begin\{cases\}", stem, re.I):
        return ParsedLinearSystemEvidence()
    normalized = stem.replace("$", "").replace(r"\leq", "≤").replace(r"\le", "≤")
    normalized = normalized.replace(r"\geq", "≥").replace(r"\ge", "≥")
    matches = list(_INEQUALITY.finditer(normalized))
    if not 2 <= len(matches) <= 4:
        return ParsedLinearSystemEvidence(
            detail_code="SYSTEM_INEQUALITY_COUNT_UNSUPPORTED",
            reason="Expected two to four explicit linear inequalities",
        )
    inequalities = tuple(
        (
            _coefficient(m["a"]),
            _coefficient(m["b"]),
            float(m["c"].replace(",", ".")),
            m["op"],
        )
        for m in matches
    )
    if any(a == 0 and b == 0 for a, b, _, _ in inequalities):
        return ParsedLinearSystemEvidence(
            match_status=TemplateMatchStatus.INVALID,
            detail_code="DEGENERATE_SYSTEM_BOUNDARY",
            reason="An inequality has no variable coefficient",
        )
    return ParsedLinearSystemEvidence(
        match_status=TemplateMatchStatus.SUPPORTED,
        inequalities=inequalities,
    )
