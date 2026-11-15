"""Illustrative circles, unit circle, and round solids with no fabricated dimensions."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus


@dataclass(frozen=True, slots=True)
class ParsedRoundSchematicEvidence:
    """Parsed evidence for round schematic figures (circles, round solids)."""

    template_id: str = "round_schematic_v1"
    template_version: int = 1
    match_status: TemplateMatchStatus = TemplateMatchStatus.UNSUPPORTED
    kind: str = ""
    angle_degrees: float | tuple[float, ...] | None = None
    wheel_data: tuple[float, float, float, float, float] | None = None
    detail_code: str | None = None
    reason: str | None = None


def parse_round_schematic_evidence(stem: str) -> ParsedRoundSchematicEvidence:
    """Parse round schematic figure evidence from problem stem."""
    # Imported Markdown may preserve doubled LaTeX backslashes.
    stem = stem.replace("\\\\", "\\")
    if (
        re.search(r"vòng\s+quay", stem, re.I)
        and re.search(r"4\s+cung\s+bằng\s+nhau", stem, re.I)
        and re.search(r"đánh\s+số\s+1\s*,\s*2\s*,\s*3\s*,\s*4", stem, re.I)
    ):
        return ParsedRoundSchematicEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            kind="spinner_four_equal_sectors",
        )
    if re.search(r"vòng\s+quay", stem, re.I) and re.search(r"cabin", stem, re.I):
        clean = re.sub(r"\s+", " ", stem.replace("$", ""))
        patterns = (
            r"bán\s+kính\s*(\d+(?:[.,]\d+)?)\s*m",
            r"cách\s+mặt\s+đất\s*(\d+(?:[.,]\d+)?)\s*m",
            r"chu\s+kỳ\s*(\d+(?:[.,]\d+)?)\s*giây",
            r"từ\s*0\s*đến\s*(\d+(?:[.,]\d+)?)\s*giây",
            r"(\d+(?:[.,]\d+)?)\s*\^\s*\\circ",
        )
        matches = [re.search(pattern, clean, re.I) for pattern in patterns]
        if any(match is None for match in matches) or not re.search(
            r"t\s*=\s*0", clean
        ):
            return ParsedRoundSchematicEvidence()
        wheel_values = tuple(
            float(match[1].replace(",", ".")) for match in matches if match is not None
        )
        radius, center_height, period, duration, phase = wheel_values
        if not (
            0 < radius < center_height <= 1000
            and 0 < period <= 1000
            and period <= duration <= 4 * period
            and 0 < phase < 360
        ):
            return ParsedRoundSchematicEvidence()
        return ParsedRoundSchematicEvidence(
            match_status=TemplateMatchStatus.SUPPORTED,
            kind="ferris_wheel_motion",
            wheel_data=(radius, center_height, period, duration, phase),
        )
    unit_circle = bool(
        re.search(
            r"đường\s+tròn\s+lượng\s+giác|(?:nửa\s+)?đường\s+tròn\s+đơn\s+vị|bán\s+kính\s*\$?[A-Z]{2}\$?.*(?:\\sin|\\cos|hình\s+chiếu)|(?:\\sin|\\cos).*(?:bán\s+kính|hình\s+chiếu)|(?:\\alpha|alpha|α)\s*=\s*\d+.*(?:\\sin|\\cos|bán\s+kính)",
            stem,
            re.I,
        )
    )
    if re.search(r"\bOxyz\b", stem, re.I) or (
        re.search(r"\bOxy\b", stem, re.I) and not unit_circle
    ):
        return ParsedRoundSchematicEvidence()
    for kind, pattern in (
        (
            "unit_circle",
            r"đường\s+tròn\s+lượng\s+giác|(?:nửa\s+)?đường\s+tròn\s+đơn\s+vị|bán\s+kính\s*\$?[A-Z]{2}\$?.*(?:\\sin|\\cos|hình\s+chiếu)|(?:\\sin|\\cos).*(?:bán\s+kính|hình\s+chiếu)|(?:\\alpha|alpha|α)\s*=\s*\d+.*(?:\\sin|\\cos|bán\s+kính)",
        ),
        ("cylinder", r"(?:hình|khối)\s+trụ"),
        ("cone", r"(?:hình|khối)\s+nón"),
        ("sphere", r"(?:mặt|hình|khối)\s+cầu"),
        ("circle", r"đường\s+tròn"),
    ):
        if re.search(pattern, stem, re.I):
            angle_degrees: float | tuple[float, ...] | None = None
            if kind == "unit_circle":
                compact = re.sub(r"\s+", "", stem.replace("$", ""))
                if re.search(r"phương\s+trình", stem, re.I) and (
                    "dâycung" in compact.casefold() or re.search(r"\bMN\b", stem)
                ):
                    if r"2\cos^2x-3\sinx+1=0" in compact and r"[0;2\pi)" in compact:
                        return ParsedRoundSchematicEvidence(
                            match_status=TemplateMatchStatus.SUPPORTED,
                            kind="unit_circle_equation_chord",
                        )
                    return ParsedRoundSchematicEvidence()
                if re.search(
                    r"\\sin\s*x\s*=\s*(?:\\frac\s*\{?1\}?\s*\{?2\}?|1/2|0\.5)", stem
                ):
                    return ParsedRoundSchematicEvidence(
                        match_status=TemplateMatchStatus.SUPPORTED,
                        kind="unit_circle_sine_equation",
                        angle_degrees=(30.0, 150.0),
                    )
                if (
                    re.search(r"(?:alpha|α)\s*(?:<|&lt;)", stem, re.I)
                    and re.search(r"tiếp\s+tuyến", stem, re.I)
                    and re.search(r"hình\s+chiếu", stem, re.I)
                    and re.search(r"\bEF\b|\bE\s*,\s*F\b", stem)
                ):
                    return ParsedRoundSchematicEvidence(
                        match_status=TemplateMatchStatus.SUPPORTED,
                        kind=(
                            "unit_circle_variable"
                            if re.search(r"\bQ\b", stem)
                            else "unit_circle_variable_no_q"
                        ),
                    )
                construction = bool(
                    re.search(r"hình\s+chiếu|tiếp\s+tuyến|dây\s+cung", stem, re.I)
                )
                angle_text = re.sub(
                    r"([+-]?)\s*\\frac\s*\{?\s*(\d*)\s*\\pi\s*\}?\s*\{?\s*(\d+)\s*\}?",
                    r"\1\2π/\3",
                    stem,
                ).replace(r"\pi", "π")
                named_angles = list(
                    re.finditer(
                        r"\\?(alpha|beta|gamma|delta|α|β|γ|δ)\s*=\s*"
                        r"([+-]?\d*)\s*π(?:\s*/\s*(\d+))?",
                        angle_text,
                        re.I,
                    )
                )
                if construction and len(named_angles) == 4:
                    expected_names = ("alpha", "beta", "gamma", "delta")
                    greek_names = {
                        "α": "alpha",
                        "β": "beta",
                        "γ": "gamma",
                        "δ": "delta",
                    }
                    if (
                        tuple(
                            greek_names.get(match[1].lower(), match[1].lower())
                            for match in named_angles
                        )
                        == expected_names
                    ):
                        construction_angles: list[float] = []
                        valid = True
                        for match in named_angles:
                            raw = match[2]
                            numerator = (
                                -1
                                if raw == "-"
                                else 1 if raw in ("", "+") else int(raw)
                            )
                            denominator = int(match[3] or "1")
                            if denominator == 0:
                                valid = False
                                break
                            construction_angles.append(180 * numerator / denominator)
                        if valid and tuple(construction_angles) == (
                            150.0,
                            -210.0,
                            510.0,
                            240.0,
                        ):
                            return ParsedRoundSchematicEvidence(
                                match_status=TemplateMatchStatus.SUPPORTED,
                                kind="unit_circle_construction",
                                angle_degrees=tuple(construction_angles),
                            )
                explicit_angles = []
                for angle_token in re.finditer(
                    r"(?<![\w])([+-]?\d*)\s*π(?:\s*/\s*(\d+))?", angle_text
                ):
                    coefficient = angle_token[1]
                    numerator = (
                        -1
                        if coefficient == "-"
                        else 1 if coefficient in ("", "+") else int(coefficient)
                    )
                    denominator = int(angle_token[2] or "1")
                    if denominator == 0 or abs(180 * numerator / denominator) > 1080:
                        return ParsedRoundSchematicEvidence()
                    explicit_angles.append(180 * numerator / denominator)
                if len(explicit_angles) > 1:
                    if len(explicit_angles) > 6:
                        return ParsedRoundSchematicEvidence()
                    angle_degrees = tuple(explicit_angles)
                    return ParsedRoundSchematicEvidence(
                        match_status=TemplateMatchStatus.SUPPORTED,
                        kind=kind,
                        angle_degrees=angle_degrees,
                    )
                if len(explicit_angles) == 1:
                    angle_degrees = explicit_angles[0]
                degree_angles = [
                    float(token.replace(",", "."))
                    for token in re.findall(
                        r"(?<![\w])([+-]?\d+(?:[.,]\d+)?)\s*(?:°|độ|\^\s*\{?\\circ\}?)",
                        angle_text,
                        re.I,
                    )
                ]
                if len(degree_angles) > 1:
                    if len(degree_angles) > 6 or any(
                        abs(value) > 1080 for value in degree_angles
                    ):
                        return ParsedRoundSchematicEvidence()
                    if (
                        re.search(
                            r"(?:\\alpha|alpha|α)\s*\+\s*(?:\\beta|beta|β)",
                            angle_text,
                            re.I,
                        )
                        and len(degree_angles) == 2
                    ):
                        degree_angles.append(sum(degree_angles))
                    return ParsedRoundSchematicEvidence(
                        match_status=TemplateMatchStatus.SUPPORTED,
                        kind=kind,
                        angle_degrees=tuple(degree_angles),
                    )
                if len(degree_angles) == 1:
                    angle_degrees = degree_angles[0]
                angle_match = re.search(
                    r"(?:góc(?:\s+lượng\s+giác)?\s*(?:[αa]|alpha|\\alpha)?\s*(?:=|bằng|là)?\s*|(?:\\alpha|alpha|α)\s*=\s*)"
                    r"([+-]?\d+(?:[.,]\d+)?)\s*(?:°|độ|\^\s*\{?\\circ\}?)",
                    angle_text,
                    re.I,
                )
                if angle_match:
                    value = float(angle_match[1].replace(",", "."))
                    if abs(value) <= 360:
                        angle_degrees = value
                    else:
                        return ParsedRoundSchematicEvidence()
                else:
                    pi_match = re.search(
                        r"(?:góc(?:\s+lượng\s+giác)?\s*(?:[αa]|alpha)?\s*(?:=|bằng|là)?\s*|(?:alpha|α)\s*=\s*)"
                        r"(?P<coefficient>[+-]?\d*)\s*π(?:\s*/\s*(?P<denominator>\d+))?",
                        angle_text,
                        re.I,
                    )
                    if pi_match:
                        raw = pi_match["coefficient"]
                        coefficient = (
                            -1 if raw == "-" else 1 if raw in ("", "+") else int(raw)
                        )
                        denominator = int(pi_match["denominator"] or "1")
                        if (
                            denominator == 0
                            or abs(180 * coefficient / denominator) > 1080
                        ):
                            return ParsedRoundSchematicEvidence()
                        angle_degrees = 180 * coefficient / denominator
            return ParsedRoundSchematicEvidence(
                match_status=TemplateMatchStatus.SUPPORTED,
                kind=(
                    "unit_semicircle_projection"
                    if kind == "unit_circle"
                    and re.search(r"nửa\s+đường\s+tròn\s+đơn\s+vị", stem, re.I)
                    and isinstance(angle_degrees, float)
                    else (
                        "unit_circle_projection"
                        if kind == "unit_circle"
                        and isinstance(angle_degrees, float)
                        and re.search(r"hình\s+chiếu\s*\$?H\b", stem, re.I)
                        else kind
                    )
                ),
                angle_degrees=angle_degrees,
            )
    return ParsedRoundSchematicEvidence()
