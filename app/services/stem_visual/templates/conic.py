"""Explicit axis-aligned conics in standard Cartesian equations."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus

if TYPE_CHECKING:
    from app.schemas.stem_visual import ConicChordData

_CENTRED = re.compile(
    r"x\^2/(?P<a>\d+(?:[.,]\d+)?)\s*(?P<op>[+-])\s*"
    r"y\^2/(?P<b>\d+(?:[.,]\d+)?)\s*=\s*1(?!\d)"
)
_PARABOLA = re.compile(
    r"(?P<square>[xy])\^2\s*=\s*(?P<k>[+-]?\d+(?:[.,]\d+)?)\s*(?P<other>[xy])\b"
)
_LATEX_AXIS_FRACTION = re.compile(
    r"\\(?:dfrac|tfrac|frac)\s*\{\s*(?P<axis>[xy])\s*\^\s*(?:\{\s*2\s*\}|2)\s*\}"
    r"\s*\{\s*(?P<denominator>\d+(?:[.,]\d+)?)\s*\}"
)


@dataclass(frozen=True, slots=True)
class ParsedConicEvidence:
    """Parsed evidence for standard conic sections (ellipse, hyperbola, parabola)."""

    template_id: str = "conic_standard_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    kind: str = ""
    parameters: tuple[float, float] = (0.0, 0.0)
    chord_data: Any = None
    detail_code: str | None = None
    reason: str | None = None


def parse_conic_evidence(stem: str) -> ParsedConicEvidence:
    """Parse standard conic section equation evidence from problem stem."""
    from app.schemas.stem_visual import ConicChordData

    clean = stem.replace("$", "").replace("²", "^2")
    clean = _LATEX_AXIS_FRACTION.sub(
        lambda match: f"{match['axis']}^2/{match['denominator']}", clean
    )
    clean = clean.replace("{", "").replace("}", "")
    match = _CENTRED.search(clean)
    if match:
        a_sq, b_sq = (float(match[key].replace(",", ".")) for key in ("a", "b"))
        if not 0 < a_sq <= 1_000_000 or not 0 < b_sq <= 1_000_000:
            return ParsedConicEvidence(
                match_status=TemplateMatchStatus.INVALID,
                detail_code="CONIC_PARAMETER_INVALID",
            )
        return ParsedConicEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            kind="ellipse" if match["op"] == "+" else "hyperbola",
            parameters=(a_sq, b_sq),
        )
    match = _PARABOLA.search(clean)
    if match and match["square"] != match["other"]:
        coefficient = float(match["k"].replace(",", "."))
        if (
            coefficient == 0
            or not math.isfinite(coefficient)
            or abs(coefficient) > 1_000_000
        ):
            return ParsedConicEvidence(
                match_status=TemplateMatchStatus.INVALID,
                detail_code="CONIC_PARAMETER_INVALID",
            )
        kind = "sideways_parabola" if match["square"] == "y" else "vertical_parabola"

        # Check for focal chord evidence (e.g. line d through focus, cutting at A, B, midpoint M)
        chord_data: ConicChordData | None = None
        if kind == "sideways_parabola" and coefficient > 0:
            has_focus = bool(re.search(r"tiêu\s*điểm", clean, re.IGNORECASE))
            coord_match = re.search(
                r"(tung|hoành)\s*độ\s*(?:bằng|=|\blà\b)?\s*([+-]?\d+(?:[.,]\d+)?)",
                clean,
                re.IGNORECASE,
            )
            if has_focus and coord_match:
                f_lbl_match = re.search(r"[tT]iêu\s*[đĐ]iểm\s+([A-Z])\b", clean)
                focus_label = f_lbl_match.group(1) if f_lbl_match else "F"

                pts_match = re.search(
                    r"cắt\s+(?:\([A-Za-z0-9]+\)\s+)?tại\s+(?:hai\s+điểm\s+)?(?:phân\s+biệt\s+)?([A-Z])\s*(?:,|và|\bvà\b)\s*([A-Z])\b",
                    clean,
                )
                seg_match = re.search(r"đoạn(?:\s+thẳng)?\s+([A-Z])([A-Z])\b", clean)
                if pts_match:
                    pt_a_lbl, pt_b_lbl = pts_match.group(1), pts_match.group(2)
                elif seg_match:
                    pt_a_lbl, pt_b_lbl = seg_match.group(1), seg_match.group(2)
                else:
                    pt_a_lbl, pt_b_lbl = "A", "B"

                mid_lbl_match = re.search(r"[tT]rung\s+[đĐ]iểm\s+([A-Z])\b", clean)
                mid_lbl = mid_lbl_match.group(1) if mid_lbl_match else "M"

                line_match = re.search(
                    r"đường\s+thẳng\s+([A-Za-z\Delta])\b", clean, re.IGNORECASE
                )
                line_lbl = line_match.group(1) if line_match else "d"

                axis = "y" if "tung" in coord_match.group(1).lower() else "x"
                val = float(coord_match.group(2).replace(",", "."))
                proj_lbl = f"{int(val)}" if val.is_integer() else f"{val}"

                x_f = coefficient / 4.0
                y_f = 0.0

                if axis == "y":
                    y_m = val
                    m = (2.0 * y_m) / coefficient
                    disc = coefficient * math.sqrt(m * m + 1.0)
                    y_1 = (coefficient * m + disc) / 2.0
                    y_2 = (coefficient * m - disc) / 2.0
                    x_1 = (y_1 * y_1) / coefficient
                    x_2 = (y_2 * y_2) / coefficient
                    x_m = (x_1 + x_2) / 2.0
                else:
                    x_m = val
                    term = (2.0 * (x_m - x_f)) / coefficient
                    m = math.sqrt(max(0.0, term))
                    y_m = (coefficient * m) / 2.0
                    disc = coefficient * math.sqrt(m * m + 1.0)
                    y_1 = (coefficient * m + disc) / 2.0
                    y_2 = (coefficient * m - disc) / 2.0
                    x_1 = (y_1 * y_1) / coefficient
                    x_2 = (y_2 * y_2) / coefficient

                chord_data = ConicChordData(
                    focus=(round(x_f, 4), round(y_f, 4)),
                    focus_label=focus_label,
                    point_a=(round(x_1, 4), round(y_1, 4)),
                    point_a_label=pt_a_lbl,
                    point_b=(round(x_2, 4), round(y_2, 4)),
                    point_b_label=pt_b_lbl,
                    midpoint=(round(x_m, 4), round(y_m, 4)),
                    midpoint_label=mid_lbl,
                    line_label=line_lbl,
                    projection_axis=axis,
                    projection_val=val,
                    projection_label=proj_lbl,
                )

        return ParsedConicEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            kind=kind,
            parameters=(coefficient, 0.0),
            chord_data=chord_data,
        )
    return ParsedConicEvidence()
