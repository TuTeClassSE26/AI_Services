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
_ONE_VARIABLE = re.compile(
    r"(?<![\w.])(?P<a>[+-]?(?:\d+(?:[.,]\d+)?)?)\s*(?P<v>[xy])\s*"
    r"(?P<op><=|>=|≤|≥|<|>)\s*(?P<c>[+-]?\d+(?:[.,]\d+)?)",
    re.I,
)
_ANY_COMPARISON = re.compile(r"<=|>=|≤|≥|<|>")


def _normalize(stem: str) -> str:
    normalized = stem.replace("$", "").replace(r"\leq", "≤").replace(r"\le", "≤")
    return normalized.replace(r"\geq", "≥").replace(r"\ge", "≥")


def _extract_inequalities(
    normalized: str,
) -> tuple[tuple[float, float, float, str], ...] | None:
    """Return every inequality, or None if any comparison stays unparsed."""
    found: list[tuple[int, tuple[float, float, float, str]]] = []
    masked = normalized
    for m in _INEQUALITY.finditer(normalized):
        row = (
            _coefficient(m["a"]),
            _coefficient(m["b"]),
            float(m["c"].replace(",", ".")),
            m["op"],
        )
        found.append((m.start(), row))
        masked = masked[: m.start()] + " " * (m.end() - m.start()) + masked[m.end() :]
    for m in _ONE_VARIABLE.finditer(masked):
        coeff = _coefficient(m["a"])
        bound = float(m["c"].replace(",", "."))
        if m["v"].lower() == "x":
            found.append((m.start(), (coeff, 0.0, bound, m["op"])))
        else:
            found.append((m.start(), (0.0, coeff, bound, m["op"])))
    if len(found) != len(_ANY_COMPARISON.findall(normalized)):
        return None
    return tuple(row for _, row in sorted(found))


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
    normalized = _normalize(stem)
    parsed = _extract_inequalities(normalized)
    if parsed is None or len(parsed) != 1:
        return ParsedLinearRegionEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="REGION_SYSTEM_UNSUPPORTED",
            reason="A single explicit linear inequality is required",
        )
    a, b, c, operator = parsed[0]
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
        c=c,
        operator=operator,
    )


def parse_linear_system_evidence(stem: str) -> ParsedLinearSystemEvidence:
    """Parse linear system inequalities evidence from problem stem."""
    if re.search(r"(?:f\s*\(\s*x\s*\)|y)\s*=\s*(?:\\begin\{cases\}|\{)", stem, re.I):
        return ParsedLinearSystemEvidence()
    if not re.search(
        r"hệ\b|miền\s+nghiệm|bất\s+phương\s+trình|\\begin\{cases\}", stem, re.I
    ):
        return ParsedLinearSystemEvidence()
    inequalities = _extract_inequalities(_normalize(stem))
    if inequalities is None or not 2 <= len(inequalities) <= 4:
        return ParsedLinearSystemEvidence(
            detail_code="SYSTEM_INEQUALITY_COUNT_UNSUPPORTED",
            reason="Expected two to four explicit linear inequalities",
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
