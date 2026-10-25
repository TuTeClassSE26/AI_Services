"""Two explicit Cartesian lines and one circle in the same Oxy stem."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from .right_triangle import TemplateMatchStatus

_NUMBER = r"[+-]?\d+(?:[.,]\d+)?"
_LINE = re.compile(
    r"đường\s+thẳng\s+d_?\{?(?P<index>[12])\}?\s*:\s*"
    r"(?P<equation>[^=.;]+?)\s*=\s*0\b",
    re.I,
)
_CIRCLE = re.compile(
    rf"đường\s+tròn\s*\(?C\)?\s*:\s*"
    rf"\(\s*x\s*(?P<xsign>[+-])\s*(?P<h>{_NUMBER})\s*\)\s*\^\s*2\s*\+\s*"
    rf"\(\s*y\s*(?P<ysign>[+-])\s*(?P<k>{_NUMBER})\s*\)\s*\^\s*2\s*=\s*(?P<r2>{_NUMBER})\b",
    re.I,
)
_TERM = re.compile(r"([+-])([^+-]+)")


@dataclass(frozen=True, slots=True)
class ParsedLineCircleEvidence:
    """Given line coefficients and circle center/radius in Oxy."""

    template_id: str = "line_circle_oxy_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    lines: tuple[tuple[float, float, float], ...] = ()
    circle: tuple[float, float, float] = (0.0, 0.0, 0.0)
    reason: str | None = None
    detail_code: str | None = None


def _line_coefficients(expression: str) -> tuple[float, float, float] | None:
    clean = re.sub(r"\s+", "", expression).replace(",", ".")
    if "=" not in clean:
        clean = clean + "=0"
    lhs, rhs = clean.split("=", 1)
    try:
        rhs_val = float(rhs)
    except ValueError:
        rhs_val = 0.0

    if not lhs.startswith(("+", "-")):
        lhs = "+" + lhs
    terms = _TERM.findall(lhs)
    a = b = c = 0.0
    for sign, term in terms:
        s = -1.0 if sign == "-" else 1.0
        if term.endswith("x"):
            coef = term[:-1]
            try:
                a += s * (float(coef) if coef else 1.0)
            except ValueError:
                return None
        elif term.endswith("y"):
            coef = term[:-1]
            try:
                b += s * (float(coef) if coef else 1.0)
            except ValueError:
                return None
        else:
            try:
                c += s * float(term)
            except ValueError:
                return None
    c -= rhs_val
    if abs(a) < 1e-9 and abs(b) < 1e-9:
        return None
    return (a, b, c)


_POINT_RE = re.compile(
    r"(?<![A-Za-z])([A-Z])\s*\(\s*([+-]?\d+(?:[.,]\d+)?)\s*[,;]\s*([+-]?\d+(?:[.,]\d+)?)\s*\)"
)
_CIRCLE_GEN = re.compile(
    rf"(?:đường\s+tròn\s*)?\(?C\)?\s*:\s*"
    rf"(?:\(\s*x\s*(?P<xsign>[+-])\s*(?P<h>{_NUMBER})\s*\)|x)\s*\^\s*2\s*\+\s*"
    rf"(?:\(\s*y\s*(?P<ysign>[+-])\s*(?P<k>{_NUMBER})\s*\)|y)\s*\^\s*2\s*=\s*(?P<r2>{_NUMBER})\b",
    re.I,
)


def parse_line_circle_evidence(stem: str) -> ParsedLineCircleEvidence:
    """Recognize lines, circles, and line-point relations in Oxy."""
    clean = stem.replace(r"\left", "").replace(r"\right", "")
    clean = clean.replace(r"\,", " ").replace("²", "^2")
    clean = re.sub(r"\^\s*\{\s*2\s*\}", "^2", clean)

    circle_match = _CIRCLE_GEN.search(clean)
    circle_tuple = (0.0, 0.0, 0.0)
    if circle_match:
        h_str = circle_match.group("h")
        h = (
            float(h_str.replace(",", "."))
            * (1 if circle_match.group("xsign") == "-" else -1)
            if h_str
            else 0.0
        )
        k_str = circle_match.group("k")
        k = (
            float(k_str.replace(",", "."))
            * (1 if circle_match.group("ysign") == "-" else -1)
            if k_str
            else 0.0
        )
        r2 = float(circle_match.group("r2").replace(",", "."))
        if r2 <= 0:
            return ParsedLineCircleEvidence(
                match_status=TemplateMatchStatus.INVALID,
                detail_code="INVALID_CIRCLE_RADIUS",
                reason="A circle must have a positive squared radius.",
            )
        if 0 < r2 <= 1000:
            circle_tuple = (h, k, math.sqrt(r2))

    # Find line tokens inside $...$ or line definitions
    tokens = re.findall(r"\$([^$]+)\$", clean)
    raw_lines: list[str] = []
    for tok in tokens:
        tok_c = tok.strip()
        if re.search(r"x\^2\s*\+\s*y\^2", tok_c):
            continue
        if "=" in tok_c and not re.search(r"\^2", tok_c):
            eq = re.sub(r"^d_?[0-9]?\s*:\s*", "", tok_c)
            raw_lines.append(eq)
    raw_lines.extend(match.group("equation") + "=0" for match in _LINE.finditer(clean))

    parsed_lines = [
        line_c for eq in raw_lines if (line_c := _line_coefficients(eq)) is not None
    ]
    if not parsed_lines and not circle_match:
        return ParsedLineCircleEvidence()

    # Check for point relations (parallel or perpendicular)
    pt_match = _POINT_RE.search(clean)
    if pt_match and len(parsed_lines) == 1:
        px = float(pt_match.group(2).replace(",", "."))
        py = float(pt_match.group(3).replace(",", "."))
        a, b, c = parsed_lines[0]
        if re.search(r"song\s+song", clean, re.I):
            # Parallel line through (px, py): a*px + b*py + c' = 0 => c' = -(a*px + b*py)
            c_prime = -(a * px + b * py)
            parsed_lines.append((a, b, c_prime))
        elif re.search(r"vuông\s+góc|\\perp", clean, re.I):
            # Perpendicular line through (px, py): b*x - a*y + c' = 0 => c' = -(b*px - a*py)
            c_prime = -(b * px - a * py)
            parsed_lines.append((b, -a, c_prime))

    if not parsed_lines and circle_tuple[2] <= 0:
        return ParsedLineCircleEvidence()

    return ParsedLineCircleEvidence(
        match_status=TemplateMatchStatus.SUPPORTED,
        lines=tuple(parsed_lines),
        circle=circle_tuple,
    )
