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


_CYLINDER = re.compile(r"(?:hình|khối)\s+trụ", re.I)
_CONE = re.compile(r"(?:hình|khối)\s+nón", re.I)
_HEMISPHERE = re.compile(r"nửa\s+(?:hình|khối|mặt)\s+cầu|bán\s+cầu", re.I)
_SPHERE = re.compile(r"(?:mặt|hình|khối)\s+cầu|quả\s+(?:bóng|cầu)|viên\s+bi", re.I)
_INSIDE = re.compile(
    r"bên\s+trong|nằm\s+trong|đặt\s+(?:vừa\s+)?(?:khít\s+)?(?:vào\s+)?trong|nội\s+tiếp|khoét|"
    r"bỏ\s+vào|thả\s+vào|tiếp\s+xúc|vừa\s+khít|cùng\s+(?:đáy|bán\s+kính\s+đáy)\s+(?:và|,)\s+(?:cùng\s+)?chiều\s+cao",
    re.I,
)

_RING = re.compile(
    r"\bvành\b(?!\s+khăn)|trụ\s+rỗng|vòng\s+đai|\bđai\s+(?:trụ|tròn)", re.I
)
# "Ống trụ" is a hollow ring only when the text gives it a wall (rỗng, two radii, a
# thickness); otherwise it is just another name for the cylinder ("phễu đặt trong ống trụ").
_TUBE = re.compile(r"ống\s+trụ", re.I)
_HOLLOW = re.compile(
    r"rỗng|bán\s+kính\s+(?:đáy\s+)?(?:trong|ngoài)|độ\s+dày|\bdày\b|thành\s+ống", re.I
)
_RING_OR_TUBE = re.compile(_RING.pattern + r"|" + _TUBE.pattern, re.I)


def hollow_tube(text: str) -> bool:
    """Whether "ống trụ" in the text names a hollow ring rather than a cylinder."""
    return bool(_TUBE.search(text) and _HOLLOW.search(text))


def _ring_pattern(text: str) -> re.Pattern[str]:
    return _RING_OR_TUBE if hollow_tube(text) else _RING


# A thin strip wrapped around the cylinder's wall (dải, băng, nhãn dán quanh lon).
_BAND = re.compile(
    r"\bdải\b|\bbăng\s+(?:keo|giấy|vải|dính|trang\s+trí|kim\s+loại|nhựa)|\bnhãn\b", re.I
)
# The ring sits on the mouth and rises above it, instead of hugging the top of the wall.
_RING_ABOVE = re.compile(
    r"mép\s+dưới\s+của\s+(?:cái\s+|chiếc\s+)?vành[^.;]{0,60}?trùng\s+(?:khít\s+)?với\s+(?:mép\s+)?miệng|"
    r"vành[^.;]{0,60}?(?:đặt|gắn|nối|hàn|lắp)\s+(?:thêm\s+)?(?:lên\s+)?(?:trên|phía\s+trên)\s+(?:của\s+)?miệng|"
    r"vành[^.;]{0,60}?nối\s+(?:dài|tiếp)\s+(?:lên|phía\s+trên)",
    re.I,
)

_CONE_BELOW = re.compile(
    r"phễu|chúc\s+xuống|(?:phần|phía|bên|nửa)\s+dưới[^.;,]{0,40}?(?:hình|khối)\s+nón|"
    r"(?:hình|khối)\s+nón[^.;,]{0,40}?(?:phía|bên|ở|đặt|gắn)\s+(?:ở\s+)?dưới",
    re.I,
)
_CONE_ABOVE = re.compile(
    r"\bmái\b|\bnắp\b|(?:phần|phía|bên|nửa)\s+trên[^.;,]{0,40}?(?:hình|khối)\s+nón|"
    r"(?:hình|khối)\s+nón[^.;,]{0,40}?(?:phía|bên|ở|đặt|gắn|úp)\s+(?:lên\s+|ở\s+)?trên",
    re.I,
)

# Composite round solids of grade 9 chapter X ("Hình trụ, hình nón, hình cầu"), drawn as an
# illustration with the textbook point names (O, O', A, B, S) and no dimensions.
# "_ring": a thin hollow cylinder (vành) around the open end of the cylinder.
ROUND_KIND_PARTS: dict[str, frozenset[str]] = {
    "cylinder": frozenset({"cylinder"}),
    "cone": frozenset({"cone"}),
    "sphere": frozenset({"sphere"}),
    "cone_in_cylinder": frozenset({"cylinder", "cone"}),
    "sphere_in_cylinder": frozenset({"cylinder", "sphere"}),
    "cylinder_cone": frozenset({"cylinder", "cone"}),  # cone on top (tower, silo)
    "funnel": frozenset({"cylinder", "cone"}),  # cone below (phễu)
    "cone_hemisphere": frozenset({"cone", "hemisphere"}),
    "cylinder_hemispheres": frozenset({"cylinder", "hemisphere"}),
    "cylinder_ring": frozenset({"cylinder", "ring"}),
    "cylinder_cone_ring": frozenset({"cylinder", "cone", "ring"}),
    "funnel_ring": frozenset({"cylinder", "cone", "ring"}),
}
# Melting one solid and casting it into another ("nung chảy quả cầu, đúc thành cốc hình trụ"):
# both solids side by side, the source on the left; a cylinder target may carry a ring.
RECAST_SOLIDS = ("sphere", "hemisphere", "cylinder", "cone")
_RECAST = re.compile(
    r"nung\s+chảy|nấu\s+chảy|tan\s+chảy|đúc\s+(?:lại\s+)?(?:thành|ra|được)|"
    r"nặn\s+(?:lại\s+)?thành|làm\s+lại\s+thành|chuyển\s+(?:toàn\s+bộ\s+)?(?:lượng\s+)?(?:nước|chất\s+lỏng)",
    re.I,
)
for _src in RECAST_SOLIDS:
    for _dst in RECAST_SOLIDS:
        if _src != _dst and _dst != "hemisphere":
            ROUND_KIND_PARTS[f"recast_{_src}_{_dst}"] = frozenset({_src, _dst})
    ROUND_KIND_PARTS[f"recast_{_src}_cylinder_ring"] = frozenset(
        {_src, "cylinder", "ring"}
    )
ROUND_KIND_PARTS.pop("recast_cylinder_cylinder_ring")
# "_above": the ring stands on the mouth; "_band": a strip wraps the cylinder's wall.
for _base in ("funnel_ring", "cylinder_ring"):
    ROUND_KIND_PARTS[f"{_base}_above"] = ROUND_KIND_PARTS[_base]
BAND_BASES = (
    "cylinder",
    "funnel",
    "funnel_ring",
    "funnel_ring_above",
    "cylinder_ring",
    "cylinder_ring_above",
)
for _base in BAND_BASES:
    ROUND_KIND_PARTS[f"{_base}_band"] = ROUND_KIND_PARTS[_base] | {"band"}
ROUND_COMPOSITE_KINDS = tuple(
    kind for kind in ROUND_KIND_PARTS if kind not in ("cylinder", "cone", "sphere")
)
# Parts the stem names that no drawing has: the figure cannot be drawn.
_UNSUPPORTED = "unsupported"


def round_solid_parts(text: str) -> frozenset[str]:
    """The round solids a text describes (cylinder, cone, sphere, hemisphere, ring)."""
    plain = text.replace("$", " ")
    hemisphere = bool(_HEMISPHERE.search(plain))
    tube_cylinder = bool(_TUBE.search(plain)) and not hollow_tube(plain)
    parts = {
        name
        for name, found in (
            ("cylinder", _CYLINDER.search(plain) or tube_cylinder),
            ("cone", _CONE.search(plain)),
            ("hemisphere", hemisphere),
            ("sphere", _SPHERE.search(plain) and not hemisphere),
            ("ring", _ring_pattern(plain).search(plain)),
            ("band", _BAND.search(plain)),
        )
        if found
    }
    return frozenset(parts)


def cone_position(text: str) -> str | None:
    """Where the text puts the cone against the cylinder: "above", "below", or None."""
    plain = text.replace("$", " ")
    below, above = bool(_CONE_BELOW.search(plain)), bool(_CONE_ABOVE.search(plain))
    if below == above:
        return None
    return "below" if below else "above"


# A cone standing inside a cylinder with its apex at the bottom ("đỉnh chúc xuống", a
# funnel, "đỉnh trùng tâm đáy dưới"). "Đỉnh là tâm đáy trên" is the textbook upright cone.
_APEX_DOWN = re.compile(
    r"chúc\s+xuống|úp\s+ngược|lộn\s+ngược|\bphễu\b|"
    r"đỉnh[^.;]{0,30}?(?:hướng|quay|chĩa)\s+xuống|"
    r"đỉnh(?:(?!đáy)[^.;]){0,30}?(?:tâm\s+)?(?:của\s+)?(?:mặt\s+)?đáy\s+dưới",
    re.I,
)


def inside_cone_apex(text: str) -> str:
    """Which way a cone inside a cylinder points: "down" when the text says so, else "up"."""
    return "down" if _APEX_DOWN.search(text.replace("$", " ")) else "up"


def _first_position(pattern: re.Pattern[str], text: str) -> int:
    found = pattern.search(text)
    return found.start() if found else len(text)


def recast_kind(text: str) -> str | None:
    """``recast_<source>_<target>[_ring]`` when one solid is melted into another, else None."""
    if not _RECAST.search(text):
        return None
    parts = round_solid_parts(text)
    solids = [part for part in RECAST_SOLIDS if part in parts]
    if len(solids) != 2:
        return None
    patterns = {
        "sphere": _SPHERE,
        "hemisphere": _HEMISPHERE,
        "cylinder": _CYLINDER,
        "cone": _CONE,
    }
    source, target = sorted(
        solids, key=lambda part: _first_position(patterns[part], text)
    )
    kind = f"recast_{source}_{target}" + ("_ring" if "ring" in parts else "")
    return kind if kind in ROUND_KIND_PARTS else None


def ring_above(text: str) -> bool:
    """Whether the ring stands on the mouth (rising above it) rather than hugging the wall."""
    return bool(_RING_ABOVE.search(text.replace("$", " ")))


def round_composite_kind(stem: str) -> str | None:
    """The composite solid a stem describes, None for a single solid, or "unsupported"."""
    text = stem.replace("$", " ")
    kind = _base_composite_kind(text)
    if kind in ("funnel_ring", "cylinder_ring") and ring_above(text):
        kind = f"{kind}_above"
    if "band" in round_solid_parts(text):
        if kind is None and "cylinder" in round_solid_parts(text):
            kind = "cylinder"
        return f"{kind}_band" if kind in BAND_BASES else _UNSUPPORTED
    return kind


def _base_composite_kind(text: str) -> str | None:
    recast = recast_kind(text)
    if recast:
        return recast
    parts = round_solid_parts(text)
    cylinder, cone = "cylinder" in parts, "cone" in parts
    hemisphere, sphere, ring = "hemisphere" in parts, "sphere" in parts, "ring" in parts
    inside = bool(_INSIDE.search(text))
    if ring and not cylinder:
        return _UNSUPPORTED
    if cylinder and hemisphere:
        return (
            _UNSUPPORTED if ring or cone else "cylinder_hemispheres"
        )  # viên thuốc, bồn chứa
    if cone and hemisphere:
        return "cone_hemisphere"  # kem ốc quế
    if cylinder and cone:
        if inside and not ring:
            return "cone_in_cylinder"
        base = "funnel" if cone_position(text) == "below" else "cylinder_cone"
        return f"{base}_ring" if ring else base
    if cylinder and sphere:
        return _UNSUPPORTED if ring or not inside else "sphere_in_cylinder"
    if cylinder and ring:
        return "cylinder_ring"
    return None


def round_figure_mismatch(stem: str, figure_source: str) -> str:
    """Why the drawn solid differs from the one the stem describes ("" when they agree)."""
    kind = round_composite_kind(figure_source)
    if kind is None:
        drawn = round_solid_parts(figure_source)
        kind = next(
            (name for name, parts in ROUND_KIND_PARTS.items() if parts == drawn), None
        )
    if kind is None or kind == _UNSUPPORTED:
        return "Hình này không dựng được bằng các khối được hỗ trợ."
    described = round_solid_parts(stem)
    if described and described != ROUND_KIND_PARTS[kind]:
        missing = ", ".join(
            sorted(_PART_NAMES[p] for p in described - ROUND_KIND_PARTS[kind])
        )
        extra = ", ".join(
            sorted(_PART_NAMES[p] for p in ROUND_KIND_PARTS[kind] - described)
        )
        return (
            "Hình không khớp đề: "
            + (f"đề có {missing} nhưng hình không có. " if missing else "")
            + (f"hình có {extra} nhưng đề không nói. " if extra else "")
        ).strip()
    described_recast = recast_kind(stem.replace("$", " "))
    if described_recast and kind.startswith("recast_") and described_recast != kind:
        return "Hình đặt khối ban đầu và khối đúc thành ngược với đề."
    if "ring" in ROUND_KIND_PARTS[kind] and not kind.startswith("recast_"):
        stem_above, drawn_above = ring_above(stem), "_above" in kind
        if stem_above != drawn_above:
            return (
                "Vành vẽ sai vị trí: đề "
                + (
                    "đặt vành lên trên miệng"
                    if stem_above
                    else "cho vành ôm quanh thân"
                )
                + ", hình vẽ khác."
            )
    position = cone_position(stem)
    if position and kind.startswith(("funnel", "cylinder_cone")):
        drawn_position = "below" if kind.startswith("funnel") else "above"
        if position != drawn_position:
            return (
                "Hình ngược chiều với đề: đề đặt hình nón "
                + ("ở dưới hình trụ" if position == "below" else "ở trên hình trụ")
                + ", hình vẽ ngược lại."
            )
    return ""


def figure_stem_mismatch(stem: str, figure_source: str) -> str:
    """Why a round-solid figure does not show the solid the question describes ("" if it does).

    Only figures of round solids are checked; any other figure gives "".
    """
    from app.services.figure_ir.codec import decode

    ir = decode(figure_source)
    if ir is not None:
        return (
            _described_mismatch(stem, ir.round)
            if ir.kind == "round" and ir.round
            else ""
        )
    if not stem or not figure_source or not round_solid_parts(figure_source):
        return ""
    if (
        round_composite_kind(figure_source) is None
        and len(round_solid_parts(figure_source)) > 1
    ):
        return ""
    return round_figure_mismatch(stem, figure_source)


# Solids are named by plain words (hình trụ, hình nón...), so a difference is a real
# contradiction. A ring or a band is inferred from looser wording (vành, ống, dải, nhãn):
# the figure may not add one the stem never names, but leaving one out is the describer's
# call, not something the wording proves wrong.
_MAIN_SOLIDS = frozenset({"cylinder", "cone", "sphere", "hemisphere"})


def _described_mismatch(stem: str, figure: object) -> str:
    """Why a structured round figure clearly contradicts the solids the stem describes."""
    drawn: set[str] = set()
    cone_after_cylinder: bool | None = None
    inside_apexes: list[str] = []
    inside = getattr(figure, "arrangement", None) == "inside"
    for body in figure.bodies:  # type: ignore[attr-defined]
        kinds = [segment.kind for segment in body.segments]
        for kind in kinds:
            drawn.add({"frustum": "cone"}.get(kind, kind))
        drawn |= {collar.kind for collar in body.collars}
        if "cone" in kinds and "cylinder" in kinds:
            cone_after_cylinder = kinds.index("cone") > kinds.index("cylinder")
        if inside:
            inside_apexes += [s.apex for s in body.segments if s.kind == "cone"]
    described = round_solid_parts(stem)
    if described:
        missing = (described - drawn) & _MAIN_SOLIDS
        extra = {p for p in drawn - described if p in _PART_NAMES}
        if missing or extra:
            missing_names = ", ".join(sorted(_PART_NAMES[p] for p in missing))
            extra_names = ", ".join(sorted(_PART_NAMES[p] for p in extra))
            return (
                "Hình vẽ không khớp đề: "
                + (f"thiếu {missing_names}" if missing else "")
                + ("; " if missing and extra else "")
                + (f"thừa {extra_names}" if extra else "")
                + "."
            )
    if "up" in inside_apexes and inside_cone_apex(stem) == "down":
        return "Hình nón vẽ ngược chiều: đề cho đỉnh nón chúc xuống, hình vẽ hướng lên."
    position = cone_position(stem)
    if (
        position
        and cone_after_cylinder is not None
        and (position == "below") != cone_after_cylinder
    ):
        return "Hình nón vẽ sai phía so với hình trụ (đề và hình ngược nhau)."
    return ""


_PART_NAMES = {
    "cylinder": "hình trụ",
    "cone": "hình nón",
    "sphere": "hình cầu",
    "hemisphere": "nửa hình cầu",
    "ring": "vành trụ",
    "band": "dải quấn quanh thân trụ",
}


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
    composite = round_composite_kind(stem)
    if composite == _UNSUPPORTED:
        return ParsedRoundSchematicEvidence(
            reason="Composite round solid has a part no drawing supports"
        )
    if composite:
        # Drawn from its description (templates.round_wording), not here.
        return ParsedRoundSchematicEvidence()
    for kind, pattern in (
        (
            "unit_circle",
            r"đường\s+tròn\s+lượng\s+giác|(?:nửa\s+)?đường\s+tròn\s+đơn\s+vị|bán\s+kính\s*\$?[A-Z]{2}\$?.*(?:\\sin|\\cos|hình\s+chiếu)|(?:\\sin|\\cos).*(?:bán\s+kính|hình\s+chiếu)|(?:\\alpha|alpha|α)\s*=\s*\d+.*(?:\\sin|\\cos|bán\s+kính)",
        ),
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


# --- Dimensions written on round-solid figures -------------------------------------------------

_NUMBER = r"(\d+(?:[.,]\d+)?)\s*(cm|dm|mm|m)\b"
_DIMENSION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    # How far the band's edge is from the mouth or the base.
    (
        "gap",
        re.compile(
            r"cách\s+(?:mép\s+|miệng\s+|đáy\s+|mặt\s+)[^0-9]{0,40}?" + _NUMBER, re.I
        ),
    ),
    (
        "r_in",
        re.compile(
            r"bán\s+kính\s+(?:đáy\s+)?trong\s*(?:là|bằng|=)?\s*(?:đúng\s+bằng\s+)?"
            + _NUMBER,
            re.I,
        ),
    ),
    (
        "r_out",
        re.compile(
            r"bán\s+kính\s+(?:đáy\s+)?ngoài\s*(?:là|bằng|=)?\s*" + _NUMBER, re.I
        ),
    ),
    (
        "r",
        re.compile(
            r"(?:bán\s+kính(?:\s+đáy)?(?!\s+(?:trong|ngoài))(?:\s+[rR])?(?:\s+(?:là|bằng))?|\b[rR]\s*=)\s*=?\s*"
            + _NUMBER,
            re.I,
        ),
    ),
    ("l", re.compile(r"đường\s+sinh\s*(?:[lL]\s*)?(?:là|bằng|=)?\s*" + _NUMBER, re.I)),
    (
        "h",
        re.compile(
            r"(?:chiều\s+cao|chiều\s+dài|\bcao|\bdài|\b[hH]\s*=)\s*(?:[hH]\s*)?(?:là|bằng|=)?\s*"
            + _NUMBER,
            re.I,
        ),
    ),
)
_PART_WORDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ring", _RING),  # widened to "ống trụ" for a hollow tube, see _segments
    ("hemisphere", _HEMISPHERE),
    ("sphere", _SPHERE),
    (
        "cylinder",
        re.compile(_CYLINDER.pattern + r"|\bcốc\b|\bthân\b|ống\b|\bbồn\b", re.I),
    ),
    ("cone", re.compile(_CONE.pattern + r"|\bmái\b|ốc\s+quế|\bphễu\b", re.I)),
    # A strip, band, coat, or the question: no solid of the figure.
    ("band", _BAND),
    ("skip", re.compile(r"\bbăng\b|\blớp\b|\bsơn\b|\btính\b|\bhỏi\b|\bbiết\b", re.I)),
)


# "cùng trục với hình trụ", "mặt ngoài của phần hình trụ": a solid named again, not introduced.
_REFERENCE = re.compile(
    r"(?:với|của|quanh|so\s+với|vào|lên|trên|dưới|trong)\s+(?:(?:phần|mặt(?:\s+(?:ngoài|trong))?|"
    r"miệng(?:\s+(?:trên|dưới))?|đáy|thân|cả)\s+)*(?:một\s+|chiếc\s+|cái\s+)?$",
    re.I,
)


def _segments(text: str) -> list[tuple[str, str]]:
    """The text cut where a solid (or a strip, the paint, the question) is introduced."""
    starts: list[tuple[int, str]] = []
    for name, pattern in _PART_WORDS:
        if name == "ring":
            pattern = _ring_pattern(text)
        for match in pattern.finditer(text):
            if name != "skip" and _REFERENCE.search(
                text[max(0, match.start() - 40) : match.start()]
            ):
                continue
            starts.append((match.start(), name))
    starts.sort()
    return [
        (
            name,
            text[
                start : (starts[index + 1][0] if index + 1 < len(starts) else len(text))
            ],
        )
        for index, (start, name) in enumerate(starts)
    ]


def round_dimensions(stem: str) -> tuple[tuple[str, str], ...]:
    """Lengths the stem gives each round solid, as ``("cylinder.r", "3 cm")`` pairs.

    A length belongs to the last solid introduced before it ("cùng trục với hình trụ" only
    names a solid again). The first value of each length wins; lengths of a strip, the paint
    or the question are skipped.
    """
    text = re.sub(
        r"\\(?:text|mathrm)\s*\{\s*([^}]*)\}", r"\1", stem.replace("\\\\", "\\")
    )
    text = re.sub(r"[${}]|\\[,;!]", " ", text)
    found: dict[str, str] = {}
    for part, segment in _segments(text):
        if part == "skip":
            continue
        for key, pattern in _DIMENSION_PATTERNS:
            if key in ("r_in", "r_out") and part != "ring":
                continue
            if (key == "gap" and part != "band") or (
                part == "band" and key not in ("h", "gap")
            ):
                continue
            match = pattern.search(segment)
            if match:
                found.setdefault(f"{part}.{key}", f"{match.group(1)} {match.group(2)}")
    if "ring.r_out" not in found and "ring.r" in found:
        found["ring.r_out"] = found.pop("ring.r")
    return tuple(sorted(found.items()))
