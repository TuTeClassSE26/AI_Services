"""Function Graph Template Definition (Linear & Quadratic / Parabola) for STEM Visual Generation."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Final

from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus

PARABOLA_PATTERNS: Final[list[str]] = [
    # y = ax^2 + bx + c or y = ax^2 + bx or y = ax^2 + c or y = ax^2
    r"(?:y|f\(x\))\s*=\s*(?P<a>[-+]?(?:\d+(?:\.\d+)?)?)?\s*(?:\*?\s*)?x\^?2(?:\s*(?P<b>[-+]\s*\d+(?:\.\d+)?)\s*(?:\*?\s*)?x)?(?:\s*(?P<c>[-+]\s*\d+(?:\.\d+)?))?",
    # Parabol (P): y = ...
    r"parabol\s*(?:\([A-Za-z]\))?\s*:\s*(?:y|f\(x\))\s*=\s*(?P<a>[-+]?(?:\d+(?:\.\d+)?)?)?\s*(?:\*?\s*)?x\^?2(?:\s*(?P<b>[-+]\s*\d+(?:\.\d+)?)\s*(?:\*?\s*)?x)?(?:\s*(?P<c>[-+]\s*\d+(?:\.\d+)?))?",
]

LINEAR_PATTERNS: Final[list[str]] = [
    # y = ax + b
    r"(?:y|f\(x\))\s*=\s*(?P<a>[-+]?(?:\d+(?:\.\d+)?)?)\s*(?:\*?\s*)?x\s*(?P<b>[-+]\s*\d+(?:\.\d+)?)",
]


@dataclass(frozen=True, slots=True)
class ParsedFunctionGraphEvidence:
    """Structured evidence extracted from stem for function graph visual."""

    template_id: str = "function_graph_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    function_type: str = ""  # "quadratic" | "linear"
    a: float = 0.0
    b: float = 0.0
    c: float = 0.0
    expression_latex: str = ""
    domain_min: float = -5.0
    domain_max: float = 5.0
    vertex: tuple[float, float] | None = None
    y_intercept: float = 0.0
    x_intercepts: tuple[float, ...] = ()
    given_point: tuple[float, float] | None = None
    given_line: tuple[float, float] | None = None
    tangent_requested: bool = False
    intersections_requested: bool = False
    unknown_target: str = ""
    detail_code: str | None = None
    reason: str = ""
    evidence_spans: tuple[tuple[int, int], ...] = ()


def _clean_number(val_str: str | None, default: float) -> float:
    if val_str is None:
        return default
    cleaned = val_str.replace(" ", "").replace("*", "")
    if cleaned in ("", "+"):
        return 1.0
    if cleaned == "-":
        return -1.0
    try:
        return float(cleaned)
    except ValueError:
        return default


_CURVE_DEF = re.compile(
    r"(?<![\w])(?:y|f\s*\(\s*x\s*\))\s*=\s*(?!f\s*\()[-+]?\s*"
    r"(?:\d+(?:[.,]\d+)?\s*\*?\s*)?x",
    re.I,
)
_LINE_DEF = re.compile(r"\bd\s*:\s*y\s*=", re.I)


def _undrawable_request(
    stem: str,
    given_point: tuple[float, float] | None,
    given_line: tuple[float, float] | None,
) -> str | None:
    """Return why this stem needs more than one drawn function, else None."""
    curves = len(_CURVE_DEF.findall(stem)) - (1 if given_line else 0)
    if curves > 1:
        return "More than one function graph is requested; only one is drawable"
    if re.search(r"cát\s+tuyến", stem, re.I):
        return "Secant lines are not drawable by function_graph_v1"
    if re.search(r"∫|tích\s+phân|miền\s+giới\s+hạn|diện\s+tích", stem, re.I):
        return "Bounded regions and integrals are not drawable by function_graph_v1"
    if re.search(r"(?:trên|với)\s*(?:đoạn|khoảng)?\s*[\[(]\s*[-+]?\d", stem, re.I):
        return "A restricted domain is not drawable by function_graph_v1"
    if re.search(r"tiếp\s+tuyến", stem, re.I) and given_point is None:
        return "A tangent needs an explicit point A(x; y)"
    return None


def parse_function_graph_evidence(stem: str) -> ParsedFunctionGraphEvidence:
    """Parse question stem against function_graph_v1 template grammar."""
    clean_stem = stem.replace("$", "").replace("²", "^2")
    clean_stem = re.sub(r"\^\s*\{\s*2\s*\}", "^2", clean_stem)
    point_match = re.search(
        r"\bA\s*\(\s*([+-]?\d+(?:[.,]\d+)?)\s*[;,]\s*([+-]?\d+(?:[.,]\d+)?)\s*\)",
        clean_stem,
    )
    given_point = (
        (
            float(point_match[1].replace(",", ".")),
            float(point_match[2].replace(",", ".")),
        )
        if point_match
        else None
    )
    line_match = re.search(
        r"(?:\bd\s*:\s*|đường\s+thẳng\s*(?:d\s*:\s*)?)y\s*=\s*([+-]?\d*(?:[.,]\d+)?)?\s*x\s*([+-]\s*\d+(?:[.,]\d+)?)?",
        clean_stem,
        re.I,
    )
    given_line = None
    if line_match:
        slope = _clean_number(line_match[1], 1.0)
        intercept = _clean_number(line_match[2], 0.0)
        given_line = (slope, intercept)

    undrawable = _undrawable_request(clean_stem, given_point, given_line)
    if undrawable is not None:
        return ParsedFunctionGraphEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="UNSUPPORTED_VISUAL_SCOPE",
            reason=undrawable,
        )

    # 1. Try Parabola / Quadratic
    for pat in PARABOLA_PATTERNS:
        match = re.search(pat, clean_stem, re.IGNORECASE)
        if match:
            a_val = _clean_number(match.group("a"), 1.0)
            if math.isclose(a_val, 0.0):
                continue
            b_val = _clean_number(match.group("b"), 0.0)
            c_val = _clean_number(match.group("c"), 0.0)

            # Vertex: x_v = -b / (2a), y_v = f(x_v)
            x_v = -b_val / (2.0 * a_val)
            y_v = a_val * (x_v**2) + b_val * x_v + c_val

            # Intercepts
            delta = b_val**2 - 4.0 * a_val * c_val
            roots: list[float] = []
            if delta > 1e-6:
                r1 = (-b_val - math.sqrt(delta)) / (2.0 * a_val)
                r2 = (-b_val + math.sqrt(delta)) / (2.0 * a_val)
                roots = sorted([round(r1, 2), round(r2, 2)])
            elif abs(delta) <= 1e-6:
                roots = [round(x_v, 2)]

            span = match.span()
            d_min = math.floor(min(x_v - 3.0, min(roots) - 1.0 if roots else x_v - 3.0))
            d_max = math.ceil(max(x_v + 3.0, max(roots) + 1.0 if roots else x_v + 3.0))

            return ParsedFunctionGraphEvidence(
                match_status=TemplateMatchStatus.SUPPORTED,
                function_type="quadratic",
                a=a_val,
                b=b_val,
                c=c_val,
                expression_latex=f"y = {a_val}x^2 + {b_val}x + {c_val}",
                domain_min=float(d_min),
                domain_max=float(d_max),
                vertex=(round(x_v, 2), round(y_v, 2)),
                y_intercept=c_val,
                x_intercepts=tuple(roots),
                given_point=given_point,
                given_line=given_line,
                tangent_requested=bool(
                    given_point and re.search(r"tiếp\s+tuyến", clean_stem, re.I)
                ),
                intersections_requested=bool(
                    given_line and re.search(r"giao\s+điểm", clean_stem, re.I)
                ),
                evidence_spans=(span,),
            )

    # 2. Try Linear (y = ax + b)
    for pat in LINEAR_PATTERNS:
        match = re.search(pat, clean_stem, re.IGNORECASE)
        if match:
            a_val = _clean_number(match.group("a"), 1.0)
            b_val = _clean_number(match.group("b"), 0.0)
            span = match.span()
            x_root = -b_val / a_val if not math.isclose(a_val, 0.0) else 0.0

            return ParsedFunctionGraphEvidence(
                match_status=TemplateMatchStatus.SUPPORTED,
                function_type="linear",
                a=a_val,
                b=b_val,
                c=0.0,
                expression_latex=f"y = {a_val}x + {b_val}",
                domain_min=round(x_root - 4.0, 1),
                domain_max=round(x_root + 4.0, 1),
                y_intercept=b_val,
                x_intercepts=(
                    (round(x_root, 2),) if not math.isclose(a_val, 0.0) else ()
                ),
                evidence_spans=(span,),
            )

    return ParsedFunctionGraphEvidence(
        match_status=TemplateMatchStatus.UNSUPPORTED,
        detail_code="UNSUPPORTED_VISUAL_SCOPE",
        reason="Question stem does not contain a supported linear or quadratic function graph formula",
    )
