"""Shared General Triangle (SAS / Angle-Sides) Template Definition for Math STEM Visual Generation."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Final

from app.services.stem_visual.templates.right_triangle import (
    SUPPORTED_UNITS,
    TemplateMatchStatus,
    segment_semantic_key,
)

UNSUPPORTED_GEOMETRY_PATTERNS: Final[list[str]] = [
    r"(?<![A-Za-z0-9])[A-Z]{2}\s*=\s*[A-Z]{2}(?![A-Za-z0-9])",
    r"\bsong\s+song\b",
    r"\bđường\s+cao\b",
    r"\btrung\s+tuyến\b",
    r"\bphân\s+giác\b",
    r"\bnội\s+tiếp\b",
    r"\bngoại\s+tiếp\b",
]


@dataclass(frozen=True, slots=True)
class ParsedGeneralTriangleEvidence:
    """Structured evidence extracted from stem for general triangle (given angle + 2 adjacent sides)."""

    template_id: str = "general_triangle_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    triangle_name: str = ""
    vertices: tuple[str, str, str] = ("", "", "")
    angle_vertex: str = ""
    angle_degrees: float = 0.0
    side1_name: str = ""
    side2_name: str = ""
    opposite_side_name: str = ""
    given_sides: tuple[tuple[str, float, str], ...] = ()
    unknown_target: str = ""
    detail_code: str | None = None
    reason: str = ""
    evidence_spans: tuple[tuple[int, int], ...] = ()


def parse_general_triangle_evidence(stem: str) -> ParsedGeneralTriangleEvidence:
    """Parse question stem against general_triangle_v1 (SAS) template grammar."""
    # 0. Check for unsupported polygons or extra complex features
    polygon_match = re.search(r"\b[A-Z]{4,}\b", stem)
    if polygon_match:
        return ParsedGeneralTriangleEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="UNSUPPORTED_VISUAL_SCOPE",
            reason=f"Question stem contains unsupported polygon: '{polygon_match.group(0)}'",
        )

    for pat in UNSUPPORTED_GEOMETRY_PATTERNS:
        match = re.search(pat, stem, re.IGNORECASE)
        if match:
            return ParsedGeneralTriangleEvidence(
                match_status=TemplateMatchStatus.UNSUPPORTED,
                detail_code="UNSUPPORTED_VISUAL_SCOPE",
                reason=f"Question stem contains unsupported relation or feature: '{match.group(0)}'",
            )

    # 1. Clean math delimiters ($) for token parsing
    clean_stem = stem.replace("$", "")

    # Check for multiple distinct triangles declared in stem (e.g. tam giác ABC và tam giác DEF)
    distinct_triangles = {
        "".join(sorted(m.upper()))
        for m in re.findall(r"tam\s+gi[áa]c\s+([A-Z]{3})", clean_stem, re.IGNORECASE)
    }
    if len(distinct_triangles) > 1:
        return ParsedGeneralTriangleEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="UNSUPPORTED_VISUAL_SCOPE",
            reason=f"Question stem contains multiple distinct triangle declarations ({len(distinct_triangles)})",
        )
    if (
        not distinct_triangles
        and len(list(re.finditer(r"\btam\s+giác\b", stem, re.IGNORECASE))) > 1
    ):
        return ParsedGeneralTriangleEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="UNSUPPORTED_VISUAL_SCOPE",
            reason="Question stem contains multiple triangle declarations",
        )

    # 2. Match Triangle Name e.g. "tam giác ABC"
    tri_match = re.search(r"tam\s+gi[áa]c\s+([A-Z]{3})", clean_stem, re.IGNORECASE)
    if not tri_match:
        return ParsedGeneralTriangleEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="UNSUPPORTED_VISUAL_SCOPE",
            reason="Question stem does not declare a 3-letter triangle (e.g. tam giác ABC)",
        )
    tri_name_raw = tri_match.group(1).upper()
    if len(set(tri_name_raw)) != 3:
        return ParsedGeneralTriangleEvidence(
            match_status=TemplateMatchStatus.INVALID,
            detail_code="INVALID_GEOMETRY_SPECIFICATION",
            reason=f"Invalid triangle vertex specification '{tri_name_raw}'",
        )
    v1, v2, v3 = tri_name_raw[0], tri_name_raw[1], tri_name_raw[2]
    tri_vertices = (v1, v2, v3)

    # 3. Match Angle declaration (e.g. \widehat{A}=120^\circ, \angle A = 120°, góc A = 120 độ)
    angle_pattern = (
        r"(?:\\widehat\{([A-Z]{1,3})\}|\\widehat\s+([A-Z]{1,3})|\\angle\s*([A-Z]{1,3})|góc\s+([A-Z]{1,3}))"
        r"\s*=\s*([0-9]+(?:[.,][0-9]+)?)\s*(?:\^\\circ|°|độ)?"
    )
    angle_matches = list(re.finditer(angle_pattern, clean_stem, re.IGNORECASE))
    if not angle_matches:
        return ParsedGeneralTriangleEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="UNSUPPORTED_VISUAL_SCOPE",
            reason="General triangle SAS template requires a declared angle (e.g. \\widehat{A} = 120°)",
        )
    if len(angle_matches) > 1:
        return ParsedGeneralTriangleEvidence(
            match_status=TemplateMatchStatus.AMBIGUOUS,
            detail_code="PROBLEM_EXTRACTION_AMBIGUOUS",
            reason="Multiple angle measures declared in stem; current slice supports single angle SAS",
        )

    am = angle_matches[0]
    raw_v = next(group.upper() for group in am.groups()[:4] if group)
    angle_v = raw_v[1] if len(raw_v) == 3 else raw_v
    if angle_v not in tri_vertices:
        return ParsedGeneralTriangleEvidence(
            match_status=TemplateMatchStatus.INVALID,
            detail_code="INVALID_GEOMETRY_SPECIFICATION",
            reason=f"Declared angle vertex '{angle_v}' does not belong to triangle '{tri_name_raw}'",
        )

    try:
        val_str = am.group(5).replace(",", ".")
        angle_val = float(val_str)
        if angle_val <= 0 or angle_val >= 180:
            return ParsedGeneralTriangleEvidence(
                match_status=TemplateMatchStatus.INVALID,
                detail_code="INVALID_GIVEN_QUANTITY",
                reason=f"Angle value must be in (0, 180) degrees, got {angle_val}",
            )
    except (ValueError, OverflowError):
        return ParsedGeneralTriangleEvidence(
            match_status=TemplateMatchStatus.INVALID,
            detail_code="INVALID_GIVEN_QUANTITY",
            reason="Cannot parse angle value as finite number",
        )

    other_vs = sorted([v for v in tri_vertices if v != angle_v])
    side1_name = f"{angle_v}{other_vs[0]}"
    side2_name = f"{angle_v}{other_vs[1]}"
    opp_side_name = f"{other_vs[0]}{other_vs[1]}"

    # 4. Parse segment length declarations e.g. AB = 7 cm, AC = 9 cm
    eq_iter = list(
        re.finditer(
            r"(?<![A-Za-z0-9])([A-Z]{2})\s*=\s*([0-9]+(?:[.,][0-9]+)?)\s*(?:(cm|dm|mm|m|km)\b)?(?![A-Za-z0-9])",
            clean_stem,
        )
    )
    seen_raw_segments: set[tuple[str, str]] = set()
    given_sides: list[tuple[str, float, str]] = []

    for m in eq_iter:
        seg_name, val_str, unit = m.groups()
        seg_name = seg_name.upper()
        # Skip if seg_name was part of the angle vertex name
        if seg_name[0] not in tri_vertices or seg_name[1] not in tri_vertices:
            continue

        unit_clean = (unit or "").lower().strip()
        if unit_clean and unit_clean not in SUPPORTED_UNITS:
            return ParsedGeneralTriangleEvidence(
                match_status=TemplateMatchStatus.INVALID,
                detail_code="INVALID_GIVEN_QUANTITY",
                reason=f"Segment '{seg_name}' unit '{unit}' not supported (allowed: {sorted(SUPPORTED_UNITS)})",
            )

        try:
            val = float(val_str.replace(",", "."))
            if math.isnan(val) or math.isinf(val) or val <= 0:
                return ParsedGeneralTriangleEvidence(
                    match_status=TemplateMatchStatus.INVALID,
                    detail_code="INVALID_GIVEN_QUANTITY",
                    reason=f"Segment '{seg_name}' length must be positive finite number, got {val_str}",
                )
        except (ValueError, OverflowError):
            return ParsedGeneralTriangleEvidence(
                match_status=TemplateMatchStatus.INVALID,
                detail_code="INVALID_GIVEN_QUANTITY",
                reason=f"Cannot parse segment '{seg_name}' length value '{val_str}'",
            )

        try:
            seg_key = segment_semantic_key(seg_name[0], seg_name[1])
        except ValueError as ve:
            return ParsedGeneralTriangleEvidence(
                match_status=TemplateMatchStatus.INVALID,
                detail_code="INVALID_GEOMETRY_SPECIFICATION",
                reason=str(ve),
            )

        if seg_key in seen_raw_segments:
            return ParsedGeneralTriangleEvidence(
                match_status=TemplateMatchStatus.AMBIGUOUS,
                detail_code="PROBLEM_EXTRACTION_AMBIGUOUS",
                reason=f"Duplicate length declaration for segment '{seg_name}'",
            )
        seen_raw_segments.add(seg_key)
        given_sides.append((seg_name, val, unit_clean))

    expected_side_keys = {
        segment_semantic_key(side1_name[0], side1_name[1]),
        segment_semantic_key(side2_name[0], side2_name[1]),
    }
    if seen_raw_segments != expected_side_keys:
        return ParsedGeneralTriangleEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="UNSUPPORTED_VISUAL_SCOPE",
            reason=f"Supported SAS triangle template requires given lengths for the 2 adjacent sides ({sorted(expected_side_keys)}), got {sorted(seen_raw_segments)}",
        )

    # 5. Parse the requested quantity. Area uses the triangle itself as target.
    area_pattern = (
        r"(?i:(?:tính|tìm)\s+diện\s+tích\s+(?:tam\s+gi[áa]c\s+)?)"
        + r"\$?"
        + re.escape(tri_name_raw)
        + r"\$?(?![A-Za-z0-9])"
    )
    if re.search(area_pattern, stem):
        unknown_target = tri_name_raw
    else:
        # Segment names are case-sensitive: IGNORECASE would read "di" in "diện" as DI.
        unknown_match = re.search(
            r"(?i:(?:tính|tìm|độ\s+dài)\s+(?:độ\s+dài\s+|đoạn\s+thẳng\s+|cạnh\s+)*)\$?([A-Z]{2})\$?(?![A-Za-z0-9])",
            clean_stem,
        )
        # A visual-only or true/false stem need not ask for one segment.
        # Inventing the opposite side as an unknown makes G3 reject a valid diagram.
        unknown_target = unknown_match.group(1) if unknown_match else ""

    return ParsedGeneralTriangleEvidence(
        match_status=TemplateMatchStatus.SUPPORTED,
        triangle_name=tri_name_raw,
        vertices=tri_vertices,
        angle_vertex=angle_v,
        angle_degrees=angle_val,
        side1_name=side1_name,
        side2_name=side2_name,
        opposite_side_name=opp_side_name,
        given_sides=tuple(given_sides),
        unknown_target=unknown_target,
    )
