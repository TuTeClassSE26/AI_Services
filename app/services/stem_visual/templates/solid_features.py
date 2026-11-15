"""Explicit auxiliary features for elementary solids.

Only facts stated in the request become student-facing features.  The returned
ratios are evaluated in the 3D scene before projection.
"""

from __future__ import annotations

import re


def parse_solid_features(
    stem: str, vertices: tuple[str, ...]
) -> tuple[tuple[tuple[str, str, str, float], ...], tuple[tuple[str, str], ...], bool]:
    """Extract explicitly named points and segments from a solid request."""
    clean = stem.replace("$", "").replace(r"\'", "'")
    available = set(vertices)
    points: dict[str, tuple[str, str, str, float]] = {}

    # "M,N lần lượt là trung điểm SA,SB" and "M,N,P là trung điểm ...".
    midpoint_group = re.search(
        r"\b([MNP](?:\s*,\s*[MNP])+)\s+(?:lần\s+lượt\s+)?là\s+trung\s+điểm\s+"
        r"([A-Z]{2}(?:\s*,\s*[A-Z]{2})+)",
        clean,
        re.I,
    )
    if midpoint_group:
        names = re.findall(r"[MNP]", midpoint_group[1])
        edges = re.findall(r"[A-Z]{2}", midpoint_group[2])
        if len(names) == len(edges):
            for name, edge in zip(names, edges, strict=True):
                if name not in available and set(edge) <= available:
                    points[name] = (name, edge[0], edge[1], 0.5)

    for match in re.finditer(
        r"\b([MNP])\s+(?:là\s+)?trung\s+điểm\s+(?:của\s+)?([A-Z]{2})\b",
        clean,
        re.I,
    ):
        name, edge = match[1], match[2]
        if name not in available and name not in points and set(edge) <= available:
            points[name] = (name, edge[0], edge[1], 0.5)

    for match in re.finditer(
        r"\b([MNP])\s+(?:là\s+điểm\s+)?thuộc\s+cạnh\s+([A-Z]{2})\b", clean, re.I
    ):
        name, edge = match[1], match[2]
        if name not in available and set(edge) <= available and name not in points:
            points[name] = (name, edge[0], edge[1], 0.5)

    # The intersection of the two diagonals is a stated point, not a solved label.
    diagonal_center = bool(
        set("ABCD") <= available
        and re.search(
            r"\bO\s*=\s*AC\s*\\cap\s*BD|\bO\s+là\s+tâm\s+đáy|\btâm\s+O\b", clean, re.I
        )
    )
    if diagonal_center:
        points["O"] = ("O", "A", "C", 0.5)

    named = available | set(points)
    segments: set[tuple[str, str]] = set()
    for match in re.finditer(
        r"(?:nối|đoạn|đường)\s+([A-Z]{2})(?:\s*[,;]\s*([A-Z]{2}))*", clean, re.I
    ):
        for edge in re.findall(r"[A-Z]{2}", match.group(0)):
            if set(edge) <= named:
                segments.add((edge[0], edge[1]))
    for edge in re.findall(r"\b([A-Z]{2})\b", clean):
        if set(edge) <= named and set(edge) & set(points):
            segments.add((edge[0], edge[1]))
    if (
        re.search(r"(?:vẽ|dựng|minh\s+họa)\s+(?:thiết\s+diện\s+)?MNP\b", clean, re.I)
        and set("MNP") <= named
    ):
        segments.update({("M", "N"), ("N", "P"), ("P", "M")})
    if (
        diagonal_center
        and re.search(r"giao\s+tuyến|\bSO\b", clean, re.I)
        and "S" in named
    ):
        segments.update({("A", "C"), ("B", "D"), ("S", "O")})
    return tuple(points.values()), tuple(sorted(segments)), diagonal_center
