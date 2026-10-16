"""Conservative coordinate and vector diagrams backed by explicit point data."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus

_POINT = re.compile(
    r"(?<![A-Za-z])([A-Z])\s*\(\s*([+-]?\d+(?:[.,]\d+)?)\s*;\s*"
    r"([+-]?\d+(?:[.,]\d+)?)(?:\s*;\s*([+-]?\d+(?:[.,]\d+)?))?\s*\)"
)
_POINT_COMMA = re.compile(
    r"(?<![A-Za-z])([A-Z])\s*\(\s*([+-]?\d+)\s*,\s*([+-]?\d+)(?:\s*,\s*([+-]?\d+))?\s*\)"
)
_VECTOR = re.compile(
    r"(?:vect[oơ]|vector|\\overrightarrow\s*\{?|\\vec\s*\{?)\s*([A-Z])\s*([A-Z])", re.I
)
_MOTION = re.compile(
    r"\b(?:đi|di\s+chuyển|chuyển\s+động)\s+từ\s+([A-Z])\s*\([^)]*\)\s+đến\s+([A-Z])",
    re.I,
)


@dataclass(frozen=True, slots=True)
class ParsedCoordinateEvidence:
    """Parsed evidence for 2D/3D coordinate points and vectors."""

    template_id: str = "coordinate_plane_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    points: tuple[tuple[str, tuple[float, ...]], ...] = ()
    vector_endpoints: tuple[str, str] | None = None
    vectors: tuple[tuple[str, str], ...] = ()
    detail_code: str | None = None
    reason: str | None = None


def parse_coordinate_evidence(stem: str) -> ParsedCoordinateEvidence:
    """Parse explicit 2D/3D coordinate points and vectors from problem stem."""
    if re.search(
        r"đồ\s+thị|hàm\s+số|đường\s+tròn|elip|hypebol|parabol|mặt\s+cầu|phương\s+trình\s+mặt\s+phẳng",
        stem,
        re.I,
    ):
        return ParsedCoordinateEvidence()
    clean = stem.replace("$", "")
    matches = list(_POINT.finditer(clean))
    matches += [
        m
        for m in _POINT_COMMA.finditer(clean)
        if not any(
            m.start() < existing.end() and existing.start() < m.end()
            for existing in matches
        )
    ]
    matches.sort(key=lambda m: m.start())
    if not matches:
        return ParsedCoordinateEvidence()
    dimensions = {3 if m.group(4) is not None else 2 for m in matches}
    if len(dimensions) != 1:
        return ParsedCoordinateEvidence(
            match_status=TemplateMatchStatus.AMBIGUOUS,
            detail_code="MIXED_COORDINATE_DIMENSIONS",
            reason="Point coordinates mix Oxy and Oxyz dimensions",
        )
    dimension = dimensions.pop()
    if dimension == 3 and not re.search(r"\bOxyz\b|không\s+gian", stem, re.I):
        return ParsedCoordinateEvidence()
    if dimension == 2 and not re.search(
        r"\bOxy\b|tọa\s+độ|vect[oơ]|vector", stem, re.I
    ):
        return ParsedCoordinateEvidence()
    points: dict[str, tuple[float, ...]] = {}
    for match in matches:
        name = match.group(1)
        values = tuple(
            float(match.group(i).replace(",", ".")) for i in range(2, dimension + 2)
        )
        if name in points and points[name] != values:
            return ParsedCoordinateEvidence(
                match_status=TemplateMatchStatus.AMBIGUOUS,
                detail_code="CONFLICTING_POINT_COORDINATES",
                reason=f"Point {name} has conflicting coordinates",
            )
        points[name] = values
    if len(points) > 12 or any(
        abs(value) > 1_000_000 for p in points.values() for value in p
    ):
        return ParsedCoordinateEvidence(
            match_status=TemplateMatchStatus.UNSUPPORTED,
            detail_code="COORDINATE_RANGE_UNSUPPORTED",
            reason="Too many points or coordinates outside supported drawing range",
        )
    vector_matches = list(_VECTOR.finditer(stem))
    motion_match = _MOTION.search(stem)
    vectors = tuple(
        dict.fromkeys(
            (match.group(1), match.group(2))
            for match in vector_matches
            if match.group(1) in points and match.group(2) in points
        )
    )
    if not vectors and motion_match:
        motion_vector = (motion_match.group(1), motion_match.group(2))
        if motion_vector[0] in points and motion_vector[1] in points:
            vectors = (motion_vector,)
    vector = vectors[0] if vectors else None
    template_id = (
        "coordinate_space_v1"
        if dimension == 3
        else (
            "coordinate_motion_v1"
            if motion_match and vector
            else "vector_coordinate_v1" if vector else "coordinate_plane_v1"
        )
    )
    return ParsedCoordinateEvidence(
        template_id=template_id,
        match_status=TemplateMatchStatus.SUPPORTED,
        points=tuple(points.items()),
        vector_endpoints=vector,
        vectors=vectors,
    )
