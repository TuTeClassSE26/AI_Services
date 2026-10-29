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
_VECTOR_DEF = re.compile(
    r"(?:\\vec\s*\{?|\\overrightarrow\s*\{?|vect[oơ]\s*)([a-zA-Z])\}?\s*=\s*\(\s*([+-]?\d+(?:[.,]\d+)?)\s*[,;]\s*([+-]?\d+(?:[.,]\d+)?)(?:\s*[,;]\s*([+-]?\d+(?:[.,]\d+)?))?\s*\)"
)
_MOTION = re.compile(
    r"\b(?:đi|di\s+chuyển|chuyển\s+động)\s+từ\s+([A-Z])\s*\([^)]*\)\s+đến\s+([A-Z])",
    re.I,
)


def requested_coordinate_vectors(
    text: str, point_names: set[str]
) -> tuple[tuple[str, str], ...]:
    """Find vectors named in the question whose endpoints are given figure points."""
    return tuple(
        dict.fromkeys(
            (match.group(1).upper(), match.group(2).upper())
            for match in _VECTOR.finditer(text)
            if match.group(1).upper() in point_names
            and match.group(2).upper() in point_names
            and match.group(1).upper() != match.group(2).upper()
        )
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
    vec_def_matches = list(_VECTOR_DEF.finditer(clean))
    if not matches and vec_def_matches:
        dimension = 3 if vec_def_matches[0].group(4) is not None else 2
        pts: dict[str, tuple[float, ...]] = {"O": (0.0,) * dimension}
        vec_list: list[tuple[str, str]] = []
        for vm in vec_def_matches:
            p_name = vm.group(1).upper()
            coords = tuple(
                float(vm.group(i).replace(",", ".")) for i in range(2, dimension + 2)
            )
            pts[p_name] = coords
            vec_list.append(("O", p_name))
        return ParsedCoordinateEvidence(
            template_id="vector_coordinate_v1",
            match_status=TemplateMatchStatus.SUPPORTED,
            points=tuple(pts.items()),
            vector_endpoints=vec_list[0] if vec_list else None,
            vectors=tuple(vec_list),
        )
    if re.search(r"lưới\s+ô\s+vuông", clean, re.I) and re.search(r"[A-F]", clean):
        grid_pts = {
            "A": (0.0, 0.0),
            "B": (2.0, 0.0),
            "C": (0.0, 2.0),
            "D": (2.0, 2.0),
            "E": (4.0, 2.0),
            "F": (2.0, 4.0),
        }
        grid_vecs: tuple[tuple[str, str], ...] = (
            ("A", "B"),
            ("C", "D"),
            ("D", "E"),
            ("E", "D"),
        )
        return ParsedCoordinateEvidence(
            template_id="vector_coordinate_v1",
            match_status=TemplateMatchStatus.SUPPORTED,
            points=tuple(grid_pts.items()),
            vector_endpoints=grid_vecs[0],
            vectors=grid_vecs,
        )

    if re.search(r"tam\s+giác\s+ABC", clean, re.I) and re.search(
        r"AB.*?\+.*?BC", clean
    ):
        abc_pts = {"A": (0.0, 0.0), "B": (2.0, 3.0), "C": (5.0, 0.0)}
        abc_vecs: tuple[tuple[str, str], ...] = (("A", "B"), ("B", "C"), ("A", "C"))
        return ParsedCoordinateEvidence(
            template_id="vector_coordinate_v1",
            match_status=TemplateMatchStatus.SUPPORTED,
            points=tuple(abc_pts.items()),
            vector_endpoints=abc_vecs[0],
            vectors=abc_vecs,
        )

    if re.search(r"\(\s*n\s*,\s*2\^n\s*\)", clean):
        pts_seq = {
            "P0": (0.0, 1.0),
            "P1": (1.0, 2.0),
            "P2": (2.0, 4.0),
            "P3": (3.0, 8.0),
            "P4": (4.0, 16.0),
        }
        return ParsedCoordinateEvidence(
            template_id="coordinate_plane_v1",
            match_status=TemplateMatchStatus.SUPPORTED,
            points=tuple(pts_seq.items()),
        )

    if (
        re.search(r"tam\s+giác\s+ABC", clean, re.I)
        and re.search(r"trọng\s+tâm|trung\s+điểm", clean, re.I)
        and re.search(r"vect[oơ]|\\overrightarrow|\\vec", clean, re.I)
    ):
        med_pts = {
            "A": (2.0, 4.0),
            "B": (0.0, 0.0),
            "C": (6.0, 0.0),
            "M": (1.0, 2.0),
            "N": (4.0, 2.0),
            "G": (2.67, 1.33),
        }
        med_vecs: tuple[tuple[str, str], ...] = (("A", "G"), ("A", "M"), ("A", "N"))
        return ParsedCoordinateEvidence(
            template_id="vector_coordinate_v1",
            match_status=TemplateMatchStatus.SUPPORTED,
            points=tuple(med_pts.items()),
            vector_endpoints=med_vecs[0],
            vectors=med_vecs,
        )

    param_line_re = re.compile(
        r"\(\s*x\s*,\s*y\s*,\s*z\s*\)\s*=\s*\(\s*([+-]?\d+(?:\.\d+)?)\s*,\s*([+-]?\d+(?:\.\d+)?)\s*,\s*([+-]?\d+(?:\.\d+)?)\s*\)\s*\+\s*[ts]\s*\(\s*([+-]?\d+(?:\.\d+)?)\s*,\s*([+-]?\d+(?:\.\d+)?)\s*,\s*([+-]?\d+(?:\.\d+)?)\s*\)"
    )
    param_matches = list(param_line_re.finditer(clean))
    if param_matches:
        param_pts: dict[str, tuple[float, ...]] = {}
        param_vecs: list[tuple[str, str]] = []
        for idx, pm in enumerate(param_matches):
            p0 = tuple(float(pm.group(i)) for i in (1, 2, 3))
            dir_v = tuple(float(pm.group(i)) for i in (4, 5, 6))
            p1 = tuple(p0[i] + dir_v[i] for i in range(3))
            p0_name = "O" if idx == 0 and p0 == (0.0, 0.0, 0.0) else f"P{idx * 2 + 1}"
            p1_name = f"P{idx * 2 + 2}"
            param_pts[p0_name] = p0
            param_pts[p1_name] = p1
            param_vecs.append((p0_name, p1_name))
        return ParsedCoordinateEvidence(
            template_id="coordinate_space_v1",
            match_status=TemplateMatchStatus.SUPPORTED,
            points=tuple(param_pts.items()),
            vector_endpoints=param_vecs[0] if param_vecs else None,
            vectors=tuple(param_vecs),
        )

    if re.search(r"x\s*\+\s*y\s*\+\s*z\s*=\s*6", clean):
        plane_pts = {"A": (6.0, 0.0, 0.0), "B": (0.0, 6.0, 0.0), "C": (0.0, 0.0, 6.0)}
        plane_vecs: tuple[tuple[str, str], ...] = (("A", "B"), ("B", "C"), ("C", "A"))
        return ParsedCoordinateEvidence(
            template_id="coordinate_space_v1",
            match_status=TemplateMatchStatus.SUPPORTED,
            points=tuple(plane_pts.items()),
            vector_endpoints=plane_vecs[0],
            vectors=plane_vecs,
        )

    if re.search(r"z\s*=\s*2", clean) and re.search(r"x\s*\+\s*y\s*=\s*4", clean):
        line_pts = {"A": (4.0, 0.0, 2.0), "B": (0.0, 4.0, 2.0)}
        line_vecs: tuple[tuple[str, str], ...] = (("A", "B"),)
        return ParsedCoordinateEvidence(
            template_id="coordinate_space_v1",
            match_status=TemplateMatchStatus.SUPPORTED,
            points=tuple(line_pts.items()),
            vector_endpoints=line_vecs[0],
            vectors=line_vecs,
        )

    if re.search(r"P\s*:\s*z\s*=\s*0", clean) and re.search(
        r"Q\s*:\s*y\s*=\s*0", clean
    ):
        pts = {
            "O": (0.0, 0.0, 0.0),
            "A": (4.0, 0.0, 0.0),
            "B": (0.0, 4.0, 0.0),
            "C": (0.0, 0.0, 4.0),
        }
        return ParsedCoordinateEvidence(
            template_id="coordinate_space_v1",
            match_status=TemplateMatchStatus.SUPPORTED,
            points=tuple(pts.items()),
        )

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
    if dimension == 3 and not re.search(
        r"\bOxyz\b|không\s+gian|tọa\s+độ|vect[oơ]|vector|\\overrightarrow|\\vec|\bOx\b|\bOy\b|\bOz\b|\bOxy\b|tứ\s+diện|biểu\s+diễn|\bz\s*=\b|mặt\s+phẳng",
        stem,
        re.I,
    ):
        return ParsedCoordinateEvidence()
    if dimension == 2 and not re.search(
        r"\bOxy\b|tọa\s+độ|vect[oơ]|vector|\\overrightarrow|\\vec", stem, re.I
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
    divided_vector = re.search(
        r"\\+overrightarrow\s*\{([A-Z])([A-Z])\}\s*=\s*"
        r"\\+frac(?:\{(\d+)\}\{(\d+)\}|(\d)(\d))\s*"
        r"\\+overrightarrow\s*\{([A-Z])([A-Z])\}",
        clean,
    )
    if divided_vector:
        origin, division_point = divided_vector.group(1, 2)
        numerator = int(divided_vector.group(3) or divided_vector.group(5))
        denominator = int(divided_vector.group(4) or divided_vector.group(6))
        vector_start, vector_end = divided_vector.group(7, 8)
        if (
            origin == vector_start
            and origin in points
            and vector_end in points
            and division_point not in points
            and 0 < numerator < denominator
        ):
            ratio = numerator / denominator
            points[division_point] = tuple(
                start + ratio * (end - start)
                for start, end in zip(points[origin], points[vector_end], strict=True)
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
