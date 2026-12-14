"""Tetrahedron sections through three explicitly named edge midpoints."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from .right_triangle import TemplateMatchStatus


@dataclass(frozen=True, slots=True)
class ParsedArbitrarySection:
    """Parsed evidence for a general tetrahedron section through edge midpoints."""

    template_id: str = "tetrahedron_arbitrary_section_v1"
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    data: tuple[str, ...] = ()
    reason: str | None = None
    detail_code: str | None = None


def parse_arbitrary_section(stem: str) -> ParsedArbitrarySection:
    """Parse general tetrahedron section evidence from problem stem."""
    if not re.search(r"thiết\s+diện|mặt\s+phẳng\s+qua", stem, re.I):
        return ParsedArbitrarySection()
    shape = re.search(r"(?:tứ\s+diện|hình\s+chóp)\s+([A-Z])\.?([A-Z]{3})", stem, re.I)
    mids = re.search(
        r"([A-Z])\s*,\s*([A-Z])\s*,\s*([A-Z])\s+lần\s+lượt\s+là\s+trung\s+điểm\s+(?:của\s+)?([A-Z]{2})\s*,\s*([A-Z]{2})\s*,\s*([A-Z]{2})",
        stem,
        re.I,
    )
    if not shape or not mids:
        return ParsedArbitrarySection()
    vertices = (shape[1] + shape[2]).upper()
    names = tuple(mids[i].upper() for i in (1, 2, 3))
    edges = tuple(mids[i].upper() for i in (4, 5, 6))
    if (
        len(set(vertices)) != 4
        or len(set(names)) != 3
        or any(n in vertices for n in names)
        or any(len(set(e)) != 2 or not set(e) <= set(vertices) for e in edges)
    ):
        return ParsedArbitrarySection()
    if len({frozenset(e) for e in edges}) != 3:
        return ParsedArbitrarySection()
    if set.intersection(*(set(e) for e in edges)):
        # Three edges from one vertex: a triangle, drawn by the solid reader.
        return ParsedArbitrarySection()
    data = (*vertices, *names, *edges)
    try:
        section_polygon(data)
    except ValueError:
        return ParsedArbitrarySection()
    return ParsedArbitrarySection(match_status=TemplateMatchStatus.SUPPORTED, data=data)


def section_polygon(
    data: tuple[str, ...],
) -> tuple[dict[str, tuple[float, float]], tuple[tuple[float, float], ...]]:
    """Intersect canonical tetrahedron with plane through three edge midpoints."""
    vertices = data[:4]
    xyz = dict(
        zip(
            vertices,
            ((0.0, 0.0, 3.0), (-2.0, -1.0, 0.0), (2.0, -1.0, 0.0), (0.0, 2.0, 0.0)),
            strict=True,
        )
    )

    def midpoint(edge):
        p, q = (xyz[v] for v in edge)
        return tuple((p[i] + q[i]) / 2 for i in range(3))

    p, q, r = (midpoint(edge) for edge in data[7:10])
    u, v = (tuple(q[i] - p[i] for i in range(3)), tuple(r[i] - p[i] for i in range(3)))
    normal = (
        u[1] * v[2] - u[2] * v[1],
        u[2] * v[0] - u[0] * v[2],
        u[0] * v[1] - u[1] * v[0],
    )
    if math.sqrt(sum(n * n for n in normal)) < 1e-8:
        raise ValueError("Section points are collinear")

    def signed(point):
        return sum(normal[i] * (point[i] - p[i]) for i in range(3))

    hits: list[tuple[float, ...]] = []
    for i in range(4):
        for j in range(i + 1, 4):
            start, end = xyz[vertices[i]], xyz[vertices[j]]
            a, b = signed(start), signed(end)
            if abs(a) < 1e-8 and abs(b) < 1e-8:
                hits.extend((start, end))
            elif a * b <= 0 and abs(a - b) > 1e-8:
                t = a / (a - b)
                hits.append(tuple(start[k] + t * (end[k] - start[k]) for k in range(3)))
    unique: list[tuple[float, ...]] = []
    for hit in hits:
        if not any(math.dist(hit, prior) < 1e-7 for prior in unique):
            unique.append(hit)
    if len(unique) < 3:
        raise ValueError("Section has fewer than three vertices")

    def project(point):
        return (
            400 + 75 * point[0] + 25 * point[1],
            470 - 50 * point[1] - 85 * point[2],
        )

    center = tuple(sum(hit[i] for hit in unique) / len(unique) for i in range(3))
    axis = u
    axis_len = math.sqrt(sum(t * t for t in axis))
    axis = tuple(t / axis_len for t in axis)
    other = (
        normal[1] * axis[2] - normal[2] * axis[1],
        normal[2] * axis[0] - normal[0] * axis[2],
        normal[0] * axis[1] - normal[1] * axis[0],
    )
    unique.sort(
        key=lambda hit: math.atan2(
            sum((hit[i] - center[i]) * other[i] for i in range(3)),
            sum((hit[i] - center[i]) * axis[i] for i in range(3)),
        )
    )
    coords = {name: project(xyz[name]) for name in vertices}
    coords.update(
        {
            name: project(midpoint(edge))
            for name, edge in zip(data[4:7], data[7:10], strict=True)
        }
    )
    polygon = tuple(project(hit) for hit in unique)
    return coords, polygon + (polygon[0],)
