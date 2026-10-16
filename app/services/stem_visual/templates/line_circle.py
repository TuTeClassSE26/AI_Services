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
    terms = _TERM.findall(clean if clean.startswith(("+", "-")) else "+" + clean)
    if not terms or "".join(sign + term for sign, term in terms).lstrip(
        "+"
    ) != clean.lstrip("+"):
        return None
    a = b = c = 0.0
    seen: set[str] = set()
    for sign, term in terms:
        kind = "x" if term.endswith("x") else "y" if term.endswith("y") else "constant"
        if kind in seen:
            return None
        seen.add(kind)
        raw = term[:-1] if kind != "constant" else term
        if raw and not re.fullmatch(r"\d+(?:\.\d+)?", raw):
            return None
        value = (-1 if sign == "-" else 1) * (float(raw) if raw else 1.0)
        if kind == "x":
            a = value
        elif kind == "y":
            b = value
        else:
            c = value
    return (
        (a, b, c)
        if (a or b) and all(math.isfinite(v) and abs(v) <= 1000 for v in (a, b, c))
        else None
    )


def parse_line_circle_evidence(stem: str) -> ParsedLineCircleEvidence:
    """Recognize two numbered lines and one explicit circle equation."""
    clean = stem.replace("$", "").replace(r"\left", "").replace(r"\right", "")
    clean = clean.replace(r"\,", " ").replace("²", "^2")
    clean = re.sub(r"\^\s*\{\s*2\s*\}", "^2", clean)
    if not re.search(r"\bOxy\b", clean, re.I):
        return ParsedLineCircleEvidence()
    line_matches = list(_LINE.finditer(clean))
    circle_matches = list(_CIRCLE.finditer(clean))
    if (
        len(line_matches) != 2
        or {m["index"] for m in line_matches} != {"1", "2"}
        or len(circle_matches) != 1
    ):
        return ParsedLineCircleEvidence()
    ordered = sorted(line_matches, key=lambda m: m["index"])
    lines = tuple(_line_coefficients(match["equation"]) for match in ordered)
    if any(line is None for line in lines):
        return ParsedLineCircleEvidence()
    circle = circle_matches[0]
    h = float(circle["h"].replace(",", ".")) * (1 if circle["xsign"] == "-" else -1)
    k = float(circle["k"].replace(",", ".")) * (1 if circle["ysign"] == "-" else -1)
    r2 = float(circle["r2"].replace(",", "."))
    if abs(h) > 10 or abs(k) > 10 or not 0 < r2 <= 100:
        return ParsedLineCircleEvidence()
    return ParsedLineCircleEvidence(
        match_status=TemplateMatchStatus.SUPPORTED,
        lines=lines,  # type: ignore[arg-type]
        circle=(h, k, math.sqrt(r2)),
    )
