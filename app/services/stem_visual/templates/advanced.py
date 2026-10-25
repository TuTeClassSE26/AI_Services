"""Conservative parsers for additional explicit THPT visual forms."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .extended_graph import _normalize, parse_graph_expression
from .right_triangle import TemplateMatchStatus


@dataclass(frozen=True, slots=True)
class ParsedRationalSign:
    """Parsed evidence for a rational function sign table."""

    template_id: str = "rational_sign_table_v1"
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    coefficients: tuple[float, float, float, float] = (0, 0, 0, 0)
    reason: str | None = None
    detail_code: str | None = None


_LINEAR = re.compile(r"(?P<a>[+-]?(?:\d+(?:[.,]\d+)?)?)x(?P<b>[+-]\d+(?:[.,]\d+)?)?$")


def _linear(raw: str) -> tuple[float, float] | None:
    raw = raw.replace(" ", "")
    match = _LINEAR.fullmatch(raw)
    if not match:
        return None
    a = match["a"]
    return (
        -1.0 if a == "-" else 1.0 if a in ("", "+") else float(a.replace(",", ".")),
        float((match["b"] or "0").replace(",", ".")),
    )


def parse_rational_sign(stem: str) -> ParsedRationalSign:
    """Parse rational function sign table evidence from problem stem."""
    if not re.search(r"(?:bảng\s+)?xét\s+dấu", stem, re.I):
        return ParsedRationalSign()
    match = re.search(
        r"\(?\s*([+-]?(?:\d+(?:[.,]\d+)?)?x(?:\s*[+-]\s*\d+(?:[.,]\d+)?)?)\s*\)?\s*/\s*\(\s*([+-]?(?:\d+(?:[.,]\d+)?)?x(?:\s*[+-]\s*\d+(?:[.,]\d+)?)?)\s*\)",
        stem,
    )
    if not match:
        return ParsedRationalSign()
    numerator, denominator = _linear(match[1]), _linear(match[2])
    if not numerator or not denominator or denominator[0] == 0 or numerator[0] == 0:
        return ParsedRationalSign()
    return ParsedRationalSign(
        match_status=TemplateMatchStatus.SUPPORTED,
        coefficients=(*numerator, *denominator),
    )


@dataclass(frozen=True, slots=True)
class ParsedPiecewise:
    """Parsed evidence for a piecewise function graph."""

    template_id: str = "piecewise_graph_v1"
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    data: tuple[str, str, float, bool] = ("", "", 0, False)
    reason: str | None = None
    detail_code: str | None = None


def parse_piecewise(stem: str) -> ParsedPiecewise:
    """Parse piecewise function graph evidence from problem stem."""
    clean = stem.replace("$", "").replace("≤", "<=").replace("≥", ">=")
    clean = clean.replace(r"\begin{cases}", "").replace(r"\end{cases}", "")
    clean = clean.replace(r"\le", "<=").replace(r"\ge", ">=")
    clean = clean.replace(r"\\", ";")
    clean = clean.replace("&", ",")
    # Two explicit branches, each followed by its domain condition.
    match = re.search(
        r"(?:f\(x\)|y)\s*=\s*\{?\s*([^;\n{}]+?)\s*(?:khi|nếu|,)\s*x\s*(<=|<|>=|>)\s*([+-]?\d+(?:[.,]\d+)?)\s*[;\n]\s*([^;\n{}]+?)\s*(?:khi|nếu|,)\s*x\s*(<=|<|>=|>)\s*([+-]?\d+(?:[.,]\d+)?)",
        clean,
        re.I,
    )
    if not match:
        return ParsedPiecewise()
    first, op1, cut1, second, op2, cut2 = match.groups()
    if float(cut1.replace(",", ".")) != float(cut2.replace(",", ".")):
        return ParsedPiecewise()
    if {op1, op2} not in ({"<", ">="}, {"<=", ">"}):
        return ParsedPiecewise()
    left_raw, right_raw = (first, second) if op1.startswith("<") else (second, first)
    left_op = op1 if op1.startswith("<") else op2
    left, right = _normalize(left_raw), _normalize(right_raw)
    try:
        parse_graph_expression(left)
        parse_graph_expression(right)
    except (SyntaxError, ValueError):
        return ParsedPiecewise()
    return ParsedPiecewise(
        match_status=TemplateMatchStatus.SUPPORTED,
        data=(left, right, float(cut1.replace(",", ".")), left_op == "<="),
    )


@dataclass(frozen=True, slots=True)
class ParsedTransformedConic:
    """Parsed evidence for a transformed conic section."""

    template_id: str = "transformed_conic_v1"
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    data: tuple[str, float, float, float, float, float] = ("", 0, 0, 0, 0, 0)
    reason: str | None = None
    detail_code: str | None = None


def parse_transformed_conic(stem: str) -> ParsedTransformedConic:
    """Parse transformed conic evidence from problem stem."""
    from .conic import parse_conic_evidence

    base = parse_conic_evidence(stem)
    if base.match_status != TemplateMatchStatus.SUPPORTED or base.kind not in (
        "ellipse",
        "hyperbola",
    ):
        return ParsedTransformedConic()
    shift = re.search(
        r"tịnh\s+tiến\s+(?:theo\s+)?(?:vect[oơ]\s*)?\(?\s*([+-]?\d+(?:[.,]\d+)?)\s*[;]\s*([+-]?\d+(?:[.,]\d+)?)\s*\)?",
        stem,
        re.I,
    )
    rotation = re.search(
        r"quay\s+(?:góc\s*)?([+-]?\d+(?:[.,]\d+)?)\s*(?:°|độ)", stem, re.I
    )
    if not shift and not rotation:
        return ParsedTransformedConic()
    h, k = (float(shift[i].replace(",", ".")) for i in (1, 2)) if shift else (0.0, 0.0)
    angle = float(rotation[1].replace(",", ".")) if rotation else 0.0
    if any(abs(v) > 1000 for v in (h, k, angle)):
        return ParsedTransformedConic()
    return ParsedTransformedConic(
        match_status=TemplateMatchStatus.SUPPORTED,
        data=(base.kind, *base.parameters, h, k, angle),
    )
