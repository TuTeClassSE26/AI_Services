"""Shared Right Triangle Template Definition for Math V1A STEM Visual Generation."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from enum import StrEnum

SUPPORTED_UNITS = {"mm", "cm", "dm", "m"}


class TemplateMatchStatus(StrEnum):
    """Classification status for template matching."""

    SUPPORTED = "SUPPORTED"
    UNSUPPORTED = "UNSUPPORTED"
    AMBIGUOUS = "AMBIGUOUS"
    INVALID = "INVALID"


def normalize_point_id(pt: str) -> str:
    """Normalize point label token to single uppercase letter A-Z."""
    p = pt.strip().upper()
    if not re.match(r"^[A-Z]$", p):
        raise ValueError(
            f"Invalid point ID '{pt}': point ID must be a single uppercase letter A-Z"
        )
    return p


def segment_semantic_key(p1: str, p2: str) -> tuple[str, str]:
    """Compute invariant unordered 2-point segment semantic key."""
    n1, n2 = normalize_point_id(p1), normalize_point_id(p2)
    if n1 == n2:
        raise ValueError(f"Degenerate segment with identical endpoints '{n1}'")
    return (n1, n2) if n1 <= n2 else (n2, n1)


def triangle_semantic_key(v1: str, v2: str, v3: str) -> tuple[str, str, str]:
    """Compute invariant unordered 3-point triangle semantic key."""
    n1, n2, n3 = normalize_point_id(v1), normalize_point_id(v2), normalize_point_id(v3)
    s = sorted([n1, n2, n3])
    if len(set(s)) < 3:
        raise ValueError(
            f"Degenerate triangle with duplicate vertices: {v1}, {v2}, {v3}"
        )
    return (s[0], s[1], s[2])


def normalize_unit_length(value: float, unit: str) -> float:
    """Normalize length value to meters. Raises ValueError for unrecognized units."""
    u = unit.lower().strip()
    if not u:
        return value  # Unitless lengths retain their numeric ratio.
    if u == "mm":
        return value / 1000.0
    if u == "cm":
        return value / 100.0
    if u == "dm":
        return value / 10.0
    if u == "m":
        return value
    raise ValueError(f"Unsupported unit '{unit}'. Allowed: {sorted(SUPPORTED_UNITS)}")


@dataclass(frozen=True, slots=True)
class ParsedTemplateEvidence:
    """Structured evidence extracted from stem according to right triangle template grammar."""

    template_id: str = "right_triangle_two_legs_hypotenuse_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    triangle_name: str = ""
    vertices: tuple[str, str, str] = ("", "", "")
    right_vertex: str = ""
    leg1_name: str = ""
    leg2_name: str = ""
    hypotenuse_name: str = ""
    given_legs: tuple[tuple[str, float, str], ...] = ()
    unknown_target: str = ""
    detail_code: str | None = None
    reason: str = ""
    evidence_spans: tuple[tuple[int, int], ...] = ()


# Pattern matching right angle vertex declarations
RIGHT_ANGLE_PATTERN = r"\bvuông\s+(?:tại|ở)\s*([A-Z])\b"

# Pattern matching right triangle template phrasing
TRIANGLE_PATTERN = r"\btam\s+giác\s*(?:vuông\s+(?:tại|ở)\s*([A-Z]))?\s+([A-Z]{3})(?:\s+vuông\s+(?:tại|ở)\s*([A-Z]))?\b"

# Keywords indicating unsupported geometric features or additional figures/relations
UNSUPPORTED_GEOMETRY_PATTERNS = [
    r"(?<![A-Za-z0-9])[A-Z]{2}\s*=\s*[A-Z]{2}(?![A-Za-z0-9])",  # Symbolic equality like AB = AC
    r"\bsong\s+song\b",
    r"\bvuông\s+góc\s+với\b",
    r"\bbằng\s+nhau\b",
    r"\btỷ\s+số\b",
    r"\bđường\s+cao\b",
    r"\btrung\s+tuyến\b",
    r"\bphân\s+giác\b",
    r"\bnội\s+tiếp\b",
    r"\bngoại\s+tiếp\b",
]


def parse_right_triangle_evidence(stem: str) -> ParsedTemplateEvidence:
    """Parse question stem against right_triangle_two_legs_hypotenuse_v1 template grammar."""
    spans: list[tuple[int, int]] = []

    # 0. Check for unsupported multi-letter polygons (case sensitive A-Z) or extra geometric relations
    polygon_match = re.search(r"\b[A-Z]{4,}\b", stem)
    if polygon_match:
        return ParsedTemplateEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="UNSUPPORTED_VISUAL_SCOPE",
            reason=f"Question stem contains unsupported polygon: '{polygon_match.group(0)}'",
        )

    for pat in UNSUPPORTED_GEOMETRY_PATTERNS:
        match = re.search(pat, stem, re.IGNORECASE)
        if match:
            return ParsedTemplateEvidence(
                match_status=TemplateMatchStatus.UNSUPPORTED,
                detail_code="UNSUPPORTED_VISUAL_SCOPE",
                reason=f"Question stem contains unsupported relation or feature: '{match.group(0)}'",
            )

    # Check for multiple triangles declared in stem
    tri_keyword_matches = list(re.finditer(r"\btam\s+giác\b", stem, re.IGNORECASE))
    if len(tri_keyword_matches) > 1:
        return ParsedTemplateEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="UNSUPPORTED_VISUAL_SCOPE",
            reason=f"Question stem contains multiple triangle declarations ({len(tri_keyword_matches)})",
        )

    # 1. Check right-angle vertex declarations
    multi_v_match = re.search(
        r"\bvuông\s+(?:tại|ở)\s*([A-Z]\s*(?:và|,)\s*[A-Z])\b", stem, re.IGNORECASE
    )
    if multi_v_match:
        return ParsedTemplateEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="UNSUPPORTED_VISUAL_SCOPE",
            reason=f"Multiple right angle vertices declared: '{multi_v_match.group(0)}'",
            evidence_spans=((multi_v_match.start(), multi_v_match.end()),),
        )

    right_iter = list(re.finditer(RIGHT_ANGLE_PATTERN, stem, re.IGNORECASE))
    right_vertices = {m.group(1).upper() for m in right_iter}
    for m in right_iter:
        spans.append((m.start(), m.end()))

    if len(right_vertices) > 1:
        return ParsedTemplateEvidence(
            match_status=TemplateMatchStatus.AMBIGUOUS,
            detail_code="PROBLEM_EXTRACTION_AMBIGUOUS",
            reason=f"Multiple conflicting right-angle vertices declared in stem: {sorted(right_vertices)}",
            evidence_spans=tuple(spans),
        )

    # 2. Match Right Triangle phrasing
    tri_match = re.search(TRIANGLE_PATTERN, stem, re.IGNORECASE)
    if not tri_match:
        return ParsedTemplateEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="UNSUPPORTED_VISUAL_SCOPE",
            reason="Question stem does not match supported V1A 2D Right Triangle template",
        )
    spans.append((tri_match.start(), tri_match.end()))

    v_right1, tri_name_raw, v_right2 = tri_match.groups()
    right_vertex = (v_right1 or v_right2 or "").upper() or (
        next(iter(right_vertices)) if right_vertices else ""
    )
    tri_name = tri_name_raw.upper()
    vertices_set = set(tri_name)
    if len(vertices_set) != 3:
        return ParsedTemplateEvidence(
            match_status=TemplateMatchStatus.INVALID,
            detail_code="INVALID_GEOMETRY_SPECIFICATION",
            reason=f"Invalid triangle vertex specification '{tri_name_raw}'",
        )

    v1, v2, v3 = tri_name[0], tri_name[1], tri_name[2]
    if not right_vertex:
        return ParsedTemplateEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="UNSUPPORTED_VISUAL_SCOPE",
            reason="Triangle has no stated right-angle vertex",
        )
    if right_vertex not in tri_name:
        return ParsedTemplateEvidence(
            match_status=TemplateMatchStatus.INVALID,
            detail_code="PROBLEM_DATA_INCOMPLETE",
            reason="Right triangle template requires a valid right-angle vertex matching triangle vertices",
        )

    other_vertices = sorted([v for v in tri_name if v != right_vertex])
    leg1_name = f"{right_vertex}{other_vertices[0]}"
    leg2_name = f"{right_vertex}{other_vertices[1]}"
    hypotenuse_name = f"{other_vertices[0]}{other_vertices[1]}"

    # 3. Parse length assignments with token boundaries
    eq_iter = list(
        re.finditer(
            r"(?<![A-Za-z0-9])([A-Z]{2})\s*=\s*([0-9]+(?:[.,][0-9]+)?)\s*([a-zA-Z°]*)(?![A-Za-z0-9])",
            stem,
        )
    )
    seen_raw_segments: set[tuple[str, str]] = set()
    given_legs: list[tuple[str, float, str]] = []

    for m in eq_iter:
        spans.append((m.start(), m.end()))
        seg_name, val_str, unit = m.groups()
        unit_clean = unit.lower().strip()

        if not unit_clean or unit_clean not in SUPPORTED_UNITS:
            return ParsedTemplateEvidence(
                match_status=TemplateMatchStatus.INVALID,
                detail_code="INVALID_GIVEN_QUANTITY",
                reason=f"Segment '{seg_name}' length is missing or has unsupported unit '{unit}' (allowed: {sorted(SUPPORTED_UNITS)})",
            )

        try:
            val = float(val_str.replace(",", "."))
            if math.isnan(val) or math.isinf(val) or val <= 0:
                return ParsedTemplateEvidence(
                    match_status=TemplateMatchStatus.INVALID,
                    detail_code="INVALID_GIVEN_QUANTITY",
                    reason=f"Segment '{seg_name}' length value must be a positive finite number, got {val_str}",
                )
        except (ValueError, OverflowError):
            return ParsedTemplateEvidence(
                match_status=TemplateMatchStatus.INVALID,
                detail_code="INVALID_GIVEN_QUANTITY",
                reason=f"Segment '{seg_name}' length value '{val_str}' cannot be parsed as a finite number",
            )

        try:
            seg_key = segment_semantic_key(seg_name[0], seg_name[1])
        except ValueError as ve:
            return ParsedTemplateEvidence(
                match_status=TemplateMatchStatus.INVALID,
                detail_code="INVALID_GEOMETRY_SPECIFICATION",
                reason=f"Invalid segment declaration '{seg_name}': {ve}",
            )

        if seg_key in seen_raw_segments:
            return ParsedTemplateEvidence(
                match_status=TemplateMatchStatus.AMBIGUOUS,
                detail_code="PROBLEM_EXTRACTION_AMBIGUOUS",
                reason=f"Duplicate or conflicting length declaration for segment '{seg_name}' in stem",
            )
        seen_raw_segments.add(seg_key)

        given_legs.append((seg_name.upper(), val, unit_clean))

    expected_leg_keys = {
        segment_semantic_key(leg1_name[0], leg1_name[1]),
        segment_semantic_key(leg2_name[0], leg2_name[1]),
    }
    if seen_raw_segments != expected_leg_keys:
        return ParsedTemplateEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="UNSUPPORTED_VISUAL_SCOPE",
            reason=f"Supported V1A right triangle template requires given length constraints for exactly the 2 legs ({sorted(expected_leg_keys)}), got {sorted(seen_raw_segments)}",
        )

    # 4. Parse unknown target with strict token boundary
    multi_target_match = re.search(
        r"(?:tính|tìm|độ\s+dài)\s+(?:đoạn\s+thẳng\s+|cạnh\s+)?([A-Z]{2,}(?:\s*(?:,|\bvà\b)\s*[A-Z]{2,})+)",
        stem,
        re.IGNORECASE,
    )
    if multi_target_match:
        return ParsedTemplateEvidence(
            match_status=TemplateMatchStatus.AMBIGUOUS,
            detail_code="PROBLEM_EXTRACTION_AMBIGUOUS",
            reason="Multiple unknown targets requested in question stem",
        )

    unknown_iter = list(
        re.finditer(
            r"(?:tính|tìm|độ\s+dài)\s+(?:đoạn\s+thẳng\s+|cạnh\s+)?(?<![A-Za-z0-9])([A-Z]{2,})(?![A-Za-z0-9])",
            stem,
            re.IGNORECASE,
        )
    )
    if not unknown_iter:
        return ParsedTemplateEvidence(
            match_status=TemplateMatchStatus.INVALID,
            detail_code="PROBLEM_DATA_INCOMPLETE",
            reason="Missing unknown target segment in question stem",
        )

    distinct_target_keys: set[tuple[str, str]] = set()
    for m in unknown_iter:
        spans.append((m.start(), m.end()))
        target_token = m.group(1).upper()
        if len(target_token) > 2:
            return ParsedTemplateEvidence(
                match_status=TemplateMatchStatus.UNSUPPORTED,
                detail_code="UNSUPPORTED_VISUAL_SCOPE",
                reason=f"Unknown target '{target_token}' is outside supported 2-point segment scope",
            )
        distinct_target_keys.add(segment_semantic_key(target_token[0], target_token[1]))

    if len(distinct_target_keys) > 1:
        return ParsedTemplateEvidence(
            match_status=TemplateMatchStatus.AMBIGUOUS,
            detail_code="PROBLEM_EXTRACTION_AMBIGUOUS",
            reason=f"Multiple unknown targets requested in question stem: {sorted(distinct_target_keys)}",
        )

    target_raw = unknown_iter[0].group(1).upper()
    target_key = segment_semantic_key(target_raw[0], target_raw[1])
    expected_hypot_key = segment_semantic_key(hypotenuse_name[0], hypotenuse_name[1])

    if target_key != expected_hypot_key:
        return ParsedTemplateEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="UNSUPPORTED_VISUAL_SCOPE",
            reason=f"Supported V1A right triangle template requires unknown target to be hypotenuse '{hypotenuse_name}', got '{target_raw}'",
        )

    return ParsedTemplateEvidence(
        match_status=TemplateMatchStatus.SUPPORTED,
        triangle_name=tri_name,
        vertices=(v1, v2, v3),
        right_vertex=right_vertex,
        leg1_name=leg1_name,
        leg2_name=leg2_name,
        hypotenuse_name=hypotenuse_name,
        given_legs=tuple(given_legs),
        unknown_target=target_raw,
        evidence_spans=tuple(spans),
    )
