"""Solid Geometry (Hình học không gian) Template Definition for STEM Visual Generation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final, Literal

from app.services.stem_visual.templates.right_triangle import (
    TemplateMatchStatus,
    normalize_point_id,
)

# Pyramids: S.ABCD, S.ABC, tứ diện ABCD
PYRAMID_QUAD_PATTERNS: Final[list[str]] = [
    r"(?:hình\s+chóp|chóp)\s+(?P<apex>[A-Z])\.(?P<base>[A-Z]{4})",
    r"(?:hình\s+chóp|chóp)\s+(?:tứ\s+giác\s+đều\s+)?(?P<apex>[A-Z])(?P<base>[A-Z]{4})",
    r"(?:cho\s+)?hình\s+chóp\s+tứ\s+giác",
]

PYRAMID_TRI_PATTERNS: Final[list[str]] = [
    r"(?:hình\s+chóp|chóp)\s+(?P<apex>[A-Z])\.(?P<base>[A-Z]{3})",
    r"(?:hình\s+chóp|chóp)\s+(?:tam\s+giác\s+đều\s+)?(?P<apex>[A-Z])(?P<base>[A-Z]{3})",
    r"(?:tứ\s+diện|hình\s+chóp\s+tam\s+giác)\s+(?P<vertices>[A-Z]{4})",
    r"(?:cho\s+)?tứ\s+diện\s+(?P<vertices_t>[A-Z]{4})",
]

# Prisms & Boxes: ABC.A'B'C', ABCD.A'B'C'D', hình lập phương, hình hộp chữ nhật
PRISM_TRI_PATTERNS: Final[list[str]] = [
    r"(?:hình\s+)?lăng\s+trụ\s+(?:tam\s+giác\s+)?(?P<bottom>[A-Z]{3})\.(?P<top>[A-Z]'?[A-Z]'?[A-Z]'?)",
    r"(?:hình\s+)?lăng\s+trụ\s+đứng\s+(?P<bottom_d>[A-Z]{3})\.(?P<top_d>[A-Z]'?[A-Z]'?[A-Z]'?)",
]

BOX_QUAD_PATTERNS: Final[list[str]] = [
    r"(?:hình\s+)?(?:hộp\s+chữ\s+nhật|lập\s+phương)\s+(?P<bottom>[A-Z]{4})\.(?P<top>[A-Z]'?[A-Z]'?[A-Z]'?[A-Z]'?)",
    r"(?:hình\s+)?(?:hộp\s+chữ\s+nhật|lập\s+phương)\s+(?P<name>[A-Z]{4}[A-Z]'?[A-Z]'?[A-Z]'?[A-Z]'?)",
    r"hình\s+lập\s+phương",
    r"hình\s+hộp\s+chữ\s+nhật",
]

PERPENDICULAR_EDGE_PATTERNS: Final[list[str]] = [
    r"(?P<edge>[A-Z]{2})\s*(?:vuông\s+góc|\_bot|\\perp)\s*(?:với\s*)?(?:mặt\s+phẳng\s+)?(?:\([A-Z]+\)|đáy)",
    r"(?:mặt\s+phẳng\s+)?(?:\([A-Z]+\)|đáy)\s*(?:vuông\s+góc|\_bot|\\perp)\s*(?:với\s*)?(?P<edge_rev>[A-Z]{2})",
]

LENGTH_PATTERNS: Final[list[str]] = [
    r"(?P<seg>[A-Z]{2})\s*=\s*(?P<val>\d+(?:[.,]\d+)?)\s*(?P<unit>cm|mm|dm|m)?",
    r"(?:độ\s+dài\s+(?:cạnh\s+)?|cạnh\s+)(?P<seg_named>[A-Z]{2})\s*(?:bằng\s*|=\s*)(?P<val_named>\d+(?:[.,]\d+)?)\s*(?P<unit_named>cm|mm|dm|m)?",
]

UNKNOWN_PATTERNS: Final[list[str]] = [
    r"(?:tính|tìm|độ\s+dài|khoảng\s+cách|thể\s+tích)(?:[^.?!;]*?)(?:cạnh|đoạn(?:\s+thẳng)?|khoảng\s+cách)?\s*(?P<target>[A-Z]{2})",
]


@dataclass(frozen=True, slots=True)
class SolidEdge:
    """An edge of a 3D solid with its display style (solid or dashed)."""

    from_vertex: str
    to_vertex: str
    style: Literal["solid", "dashed"] = "solid"


@dataclass(frozen=True, slots=True)
class ParsedSolidGeometryEvidence:
    """Structured evidence extracted from stem for solid geometry visual."""

    template_id: str = "solid_geometry_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    solid_type: str = ""  # "pyramid_quad" | "pyramid_tri" | "prism_tri" | "box_quad"
    apex: str | None = None
    base_vertices: tuple[str, ...] = ()
    all_vertices: tuple[str, ...] = ()
    edges: tuple[SolidEdge, ...] = ()
    perpendicular_edge: str | None = None
    given_lengths: tuple[tuple[str, float, str], ...] = ()
    unknown_target: str = ""
    detail_code: str | None = None
    reason: str = ""
    evidence_spans: tuple[tuple[int, int], ...] = ()


def _extract_lengths(clean_stem: str) -> list[tuple[str, float, str]]:
    results: list[tuple[str, float, str]] = []
    seen_segs: set[str] = set()
    for pat in LENGTH_PATTERNS:
        for m in re.finditer(pat, clean_stem):
            d = m.groupdict()
            seg = d.get("seg") or d.get("seg_named")
            val_str = d.get("val") or d.get("val_named")
            unit = d.get("unit") or d.get("unit_named") or "cm"
            if not seg or not val_str:
                continue
            seg_norm = "".join(
                sorted([normalize_point_id(seg[0]), normalize_point_id(seg[1])])
            )
            if seg_norm in seen_segs:
                continue
            try:
                val = float(val_str.replace(",", "."))
                results.append((seg, val, unit))
                seen_segs.add(seg_norm)
            except ValueError:
                continue
    return results


def _extract_perpendicular(clean_stem: str) -> str | None:
    for pat in PERPENDICULAR_EDGE_PATTERNS:
        m = re.search(pat, clean_stem, re.IGNORECASE)
        if m:
            d = m.groupdict()
            edge = d.get("edge") or d.get("edge_rev")
            if edge:
                return edge.strip().upper()
    return None


def _extract_unknown(clean_stem: str) -> str:
    for pat in UNKNOWN_PATTERNS:
        m = re.search(pat, clean_stem, re.IGNORECASE)
        if m:
            tgt = m.group("target")
            if tgt:
                return tgt.strip().upper()
    return ""


def parse_solid_geometry_evidence(stem: str) -> ParsedSolidGeometryEvidence:
    """Parse question stem against solid_geometry_v1 template grammar."""
    clean_stem = stem.replace("$", "")
    edges: tuple[SolidEdge, ...] = ()
    all_vs: tuple[str, ...] = ()

    # 1. Check Pyramid with Quadrilateral Base (S.ABCD)
    for pat in PYRAMID_QUAD_PATTERNS:
        m = re.search(pat, clean_stem, re.IGNORECASE)
        if m:
            apex = (
                normalize_point_id(m.group("apex"))
                if "apex" in m.groupdict() and m.group("apex")
                else "S"
            )
            base_str = (
                m.group("base")
                if "base" in m.groupdict() and m.group("base")
                else "ABCD"
            )
            base_vs = tuple(normalize_point_id(c) for c in base_str)
            if len(base_vs) != 4:
                base_vs = ("A", "B", "C", "D")

            perp = _extract_perpendicular(clean_stem)
            lengths = _extract_lengths(clean_stem)
            if not lengths:
                return ParsedSolidGeometryEvidence(
                    match_status=TemplateMatchStatus.UNSUPPORTED,
                    detail_code="UNSUPPORTED_VISUAL_SCOPE",
                    reason="Solid geometry template requires concrete numerical edge lengths",
                )
            unknown = _extract_unknown(clean_stem)

            # In standard SGK oblique projection for S.ABCD:
            # Base ABCD: A is back-left, B is front-left, C is front-right, D is back-right
            # Dashed edges: AB (or AD depending on SA perp), AD, SA (if A in back)
            # If SA perp base: A is back-left, SA is vertical dashed, AB dashed, AD dashed.
            # BC, CD, SB, SC, SD are solid!
            edges = (
                SolidEdge(base_vs[0], base_vs[1], style="dashed"),  # AB
                SolidEdge(base_vs[0], base_vs[3], style="dashed"),  # AD
                SolidEdge(base_vs[1], base_vs[2], style="solid"),  # BC
                SolidEdge(base_vs[2], base_vs[3], style="solid"),  # CD
                SolidEdge(
                    apex,
                    base_vs[0],
                    style=(
                        "dashed"
                        if perp == f"{apex}{base_vs[0]}" or perp is None
                        else "solid"
                    ),
                ),  # SA
                SolidEdge(apex, base_vs[1], style="solid"),  # SB
                SolidEdge(apex, base_vs[2], style="solid"),  # SC
                SolidEdge(apex, base_vs[3], style="solid"),  # SD
            )

            all_vs = (apex,) + base_vs
            return ParsedSolidGeometryEvidence(
                match_status=TemplateMatchStatus.SUPPORTED,
                solid_type="pyramid_quad",
                apex=apex,
                base_vertices=base_vs,
                all_vertices=all_vs,
                edges=edges,
                perpendicular_edge=perp,
                given_lengths=tuple(lengths),
                unknown_target=unknown,
                evidence_spans=(m.span(),),
            )

    # 2. Check Pyramid with Triangular Base (S.ABC / Tứ diện ABCD)
    for pat in PYRAMID_TRI_PATTERNS:
        m = re.search(pat, clean_stem, re.IGNORECASE)
        if m:
            if "vertices" in m.groupdict() and m.group("vertices"):
                v_str = m.group("vertices")
                apex = normalize_point_id(v_str[0])
                base_vs = tuple(normalize_point_id(c) for c in v_str[1:])
            elif "vertices_t" in m.groupdict() and m.group("vertices_t"):
                v_str = m.group("vertices_t")
                apex = normalize_point_id(v_str[0])
                base_vs = tuple(normalize_point_id(c) for c in v_str[1:])
            else:
                apex = (
                    normalize_point_id(m.group("apex"))
                    if "apex" in m.groupdict() and m.group("apex")
                    else "S"
                )
                base_str = (
                    m.group("base")
                    if "base" in m.groupdict() and m.group("base")
                    else "ABC"
                )
                base_vs = tuple(normalize_point_id(c) for c in base_str)

            if len(base_vs) != 3:
                base_vs = ("A", "B", "C")

            perp = _extract_perpendicular(clean_stem)
            lengths = _extract_lengths(clean_stem)
            if not lengths:
                return ParsedSolidGeometryEvidence(
                    match_status=TemplateMatchStatus.UNSUPPORTED,
                    detail_code="UNSUPPORTED_VISUAL_SCOPE",
                    reason="Solid geometry template requires concrete numerical edge lengths",
                )
            unknown = _extract_unknown(clean_stem)

            # In standard SGK oblique projection for S.ABC:
            # Base ABC: A is left, B is front-bottom, C is right
            # Dashed edge: AC (the back horizontal/diagonal edge)
            # Solid edges: AB, BC, SA, SB, SC
            edges = (
                SolidEdge(base_vs[0], base_vs[2], style="dashed"),  # AC (back)
                SolidEdge(base_vs[0], base_vs[1], style="solid"),  # AB
                SolidEdge(base_vs[1], base_vs[2], style="solid"),  # BC
                SolidEdge(apex, base_vs[0], style="solid"),  # SA
                SolidEdge(apex, base_vs[1], style="solid"),  # SB
                SolidEdge(apex, base_vs[2], style="solid"),  # SC
            )

            all_vs = (apex,) + base_vs
            return ParsedSolidGeometryEvidence(
                match_status=TemplateMatchStatus.SUPPORTED,
                solid_type="pyramid_tri",
                apex=apex,
                base_vertices=base_vs,
                all_vertices=all_vs,
                edges=edges,
                perpendicular_edge=perp,
                given_lengths=tuple(lengths),
                unknown_target=unknown,
                evidence_spans=(m.span(),),
            )

    # 3. Check Triangular Prism (ABC.A'B'C')
    for pat in PRISM_TRI_PATTERNS:
        m = re.search(pat, clean_stem, re.IGNORECASE)
        if m:
            b_str = (
                m.group("bottom")
                if "bottom" in m.groupdict() and m.group("bottom")
                else "ABC"
            )
            b_vs = tuple(normalize_point_id(c) for c in b_str[:3])
            t_vs = tuple(f"{v}p" for v in b_vs)

            perp = _extract_perpendicular(clean_stem)
            lengths = _extract_lengths(clean_stem)
            if not lengths:
                return ParsedSolidGeometryEvidence(
                    match_status=TemplateMatchStatus.UNSUPPORTED,
                    detail_code="UNSUPPORTED_VISUAL_SCOPE",
                    reason="Solid geometry template requires concrete numerical edge lengths",
                )
            unknown = _extract_unknown(clean_stem)

            edges = (
                SolidEdge(b_vs[0], b_vs[2], style="dashed"),  # AC (bottom back)
                SolidEdge(b_vs[0], b_vs[1], style="solid"),  # AB
                SolidEdge(b_vs[1], b_vs[2], style="solid"),  # BC
                SolidEdge(t_vs[0], t_vs[1], style="solid"),  # A'B'
                SolidEdge(t_vs[1], t_vs[2], style="solid"),  # B'C'
                SolidEdge(t_vs[0], t_vs[2], style="solid"),  # A'C'
                SolidEdge(b_vs[0], t_vs[0], style="solid"),  # AA'
                SolidEdge(b_vs[1], t_vs[1], style="solid"),  # BB'
                SolidEdge(b_vs[2], t_vs[2], style="solid"),  # CC'
            )

            all_vs = b_vs + t_vs
            return ParsedSolidGeometryEvidence(
                match_status=TemplateMatchStatus.SUPPORTED,
                solid_type="prism_tri",
                base_vertices=b_vs,
                all_vertices=all_vs,
                edges=edges,
                perpendicular_edge=perp,
                given_lengths=tuple(lengths),
                unknown_target=unknown,
                evidence_spans=(m.span(),),
            )

    # 4. Check Box / Cube (ABCD.A'B'C'D')
    for pat in BOX_QUAD_PATTERNS:
        m = re.search(pat, clean_stem, re.IGNORECASE)
        if m:
            b_vs = ("A", "B", "C", "D")
            t_vs = ("Ap", "Bp", "Cp", "Dp")

            perp = _extract_perpendicular(clean_stem)
            lengths = _extract_lengths(clean_stem)
            if not lengths:
                return ParsedSolidGeometryEvidence(
                    match_status=TemplateMatchStatus.UNSUPPORTED,
                    detail_code="UNSUPPORTED_VISUAL_SCOPE",
                    reason="Solid geometry template requires concrete numerical edge lengths",
                )
            unknown = _extract_unknown(clean_stem)

            # Hidden edges in standard oblique perspective: AB, AD, AA' (or A back-left)
            edges = (
                SolidEdge(b_vs[0], b_vs[1], style="dashed"),  # AB
                SolidEdge(b_vs[0], b_vs[3], style="dashed"),  # AD
                SolidEdge(b_vs[0], t_vs[0], style="dashed"),  # AA'
                SolidEdge(b_vs[1], b_vs[2], style="solid"),  # BC
                SolidEdge(b_vs[2], b_vs[3], style="solid"),  # CD
                SolidEdge(b_vs[1], t_vs[1], style="solid"),  # BB'
                SolidEdge(b_vs[2], t_vs[2], style="solid"),  # CC'
                SolidEdge(b_vs[3], t_vs[3], style="solid"),  # DD'
                SolidEdge(t_vs[0], t_vs[1], style="solid"),  # A'B'
                SolidEdge(t_vs[1], t_vs[2], style="solid"),  # B'C'
                SolidEdge(t_vs[2], t_vs[3], style="solid"),  # C'D'
                SolidEdge(t_vs[0], t_vs[3], style="solid"),  # A'D'
            )

            all_vs = b_vs + t_vs
            return ParsedSolidGeometryEvidence(
                match_status=TemplateMatchStatus.SUPPORTED,
                solid_type="box_quad",
                base_vertices=b_vs,
                all_vertices=all_vs,
                edges=edges,
                perpendicular_edge=perp,
                given_lengths=tuple(lengths),
                unknown_target=unknown,
                evidence_spans=(m.span(),),
            )

    return ParsedSolidGeometryEvidence(
        match_status=TemplateMatchStatus.UNSUPPORTED,
        detail_code="UNSUPPORTED_VISUAL_SCOPE",
        reason="Question stem does not match supported solid geometry templates (Pyramid, Prism, Cube)",
    )
