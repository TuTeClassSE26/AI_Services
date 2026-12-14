"""Round solids read from the wording, as a figure description (``figure_ir`` kind "round").

The composite kind (``round_composite_kind``) says which solids are stacked on one axis and
how; ``round_dimensions`` says which lengths the question gives each of them. Together they
make one :class:`RoundFigure`, drawn by the shared renderer with the lengths to scale.
"""

from __future__ import annotations

import re

from app.services.figure_ir.models import (
    FigureIR,
    RoundBody,
    RoundCollar,
    RoundFigure,
    RoundSegment,
)
from app.services.stem_visual.templates.figure_ir import (
    ParsedFigureIREvidence,
    evidence_from_ir,
)
from app.services.stem_visual.templates.round_schematic import (
    ROUND_KIND_PARTS,
    inside_cone_apex,
    round_composite_kind,
    round_dimensions,
)

_OUT_OF_SCOPE = re.compile(r"\bOxyz?\b|phương\s+trình\s+mặt\s+cầu|\(x\s*[-+]", re.I)
_SINGLE = (
    ("cylinder", re.compile(r"(?:hình|khối|ống)\s+trụ", re.I)),
    ("cone", re.compile(r"(?:hình|khối)\s+nón", re.I)),
    ("sphere", re.compile(r"(?:hình|khối)\s+cầu|quả\s+(?:bóng|cầu)|viên\s+bi", re.I)),
)
# The stack of each kind, top to bottom: (solid, apex) with apex for cones and half spheres.
_STACKS: dict[str, tuple[tuple[str, str], ...]] = {
    "cylinder": (("cylinder", "up"),),
    "cone": (("cone", "up"),),
    "sphere": (("sphere", "up"),),
    "cylinder_cone": (("cone", "up"), ("cylinder", "up")),
    "funnel": (("cylinder", "up"), ("cone", "down")),
    "cone_hemisphere": (("hemisphere", "up"), ("cone", "down")),
    "cylinder_hemispheres": (
        ("hemisphere", "up"),
        ("cylinder", "up"),
        ("hemisphere", "down"),
    ),
    "cylinder_ring": (("cylinder", "up"),),
    "cylinder_cone_ring": (("cone", "up"), ("cylinder", "up")),
    "funnel_ring": (("cylinder", "up"), ("cone", "down")),
}
_INSIDE = {"cone_in_cylinder": "cone", "sphere_in_cylinder": "sphere"}


def parse_round_evidence(stem: str) -> ParsedFigureIREvidence:
    """Read the round solid (or the two solids) a stem describes.

    Args:
        stem: The figure source.

    Returns:
        SUPPORTED evidence carrying the description, or UNSUPPORTED when the stem names no
        cylinder, cone or sphere this reader can stack, or is a coordinate question.
    """
    text = stem.replace("\\\\", "\\")
    if _OUT_OF_SCOPE.search(text):
        return ParsedFigureIREvidence()
    kind = round_composite_kind(text)
    if kind == "unsupported":
        return ParsedFigureIREvidence(
            reason="Composite round solid has a part no drawing supports"
        )
    if kind is None:
        kind = next((name for name, pattern in _SINGLE if pattern.search(text)), None)
    if kind is None:
        return ParsedFigureIREvidence()
    figure = _figure(kind, dict(round_dimensions(text)), inside_cone_apex(text))
    return (
        evidence_from_ir(FigureIR(kind="round", round=figure), "round_v2")
        if figure
        else ParsedFigureIREvidence()
    )


def _value(dims: dict[str, str], key: str) -> float | None:
    found = dims.get(key)
    return float(found.split()[0].replace(",", ".")) if found else None


def _unit(dims: dict[str, str]) -> str:
    return next((value.split()[1] for value in dims.values()), "cm")


def _segment(solid: str, apex: str, dims: dict[str, str]) -> RoundSegment:
    """One solid with the lengths the stem gives it (a half sphere reads a sphere's radius)."""
    own = "sphere" if solid == "hemisphere" and f"{solid}.r" not in dims else solid
    return RoundSegment(
        kind=solid,  # type: ignore[arg-type]
        r=_value(dims, f"{own}.r"),
        h=_value(dims, f"{solid}.h") if solid in ("cylinder", "cone") else None,
        l=_value(dims, f"{solid}.l") if solid == "cone" else None,
        apex=apex,  # type: ignore[arg-type]
    )


def _ring(dims: dict[str, str]) -> RoundSegment:
    return RoundSegment(
        kind="ring",
        r=_value(dims, "ring.r_out"),
        r2=_value(dims, "ring.r_in"),
        h=_value(dims, "ring.h"),
    )


def _body(kind: str, dims: dict[str, str]) -> RoundBody | None:
    """The stack a kind names, with its ring (standing or wrapped) and its band."""
    band = kind.endswith("_band")
    base = kind.removesuffix("_band")
    above = base.endswith("_above")
    base = base.removesuffix("_above")
    stack = _STACKS.get(base)
    if stack is None:
        return None
    segments = [_segment(solid, apex, dims) for solid, apex in stack]
    collars: list[RoundCollar] = []
    if base.endswith("_ring"):
        if above:
            # The ring stands on the mouth: it is part of the stack, above the cylinder.
            segments.insert(0, _ring(dims))
        else:
            # "Quanh chân tháp": at the foot of the wall; otherwise it hugs the mouth.
            on = segments.index(next(s for s in segments if s.kind == "cylinder"))
            foot = base == "cylinder_cone_ring"
            collars.append(
                RoundCollar(
                    kind="ring",
                    on=on,
                    from_top=None if foot else 0.0,
                    at_foot=foot,
                    h=_value(dims, "ring.h"),
                    r_out=_value(dims, "ring.r_out"),
                )
            )
    if band:
        on = next(
            index
            for index, segment in enumerate(segments)
            if segment.kind == "cylinder"
        )
        collars.append(
            RoundCollar(
                kind="band",
                on=on,
                from_top=_value(dims, "band.gap"),
                h=_value(dims, "band.h"),
            )
        )
    return RoundBody(segments=segments, collars=collars)


def _figure(kind: str, dims: dict[str, str], apex: str = "up") -> RoundFigure | None:
    """The whole figure: one stack, a solid inside a cylinder, or a source and its recast.

    ``apex`` is where a cone inside a cylinder points ("down" for a funnel).
    """
    unit = _unit(dims)
    if kind in _INSIDE:
        inner = _INSIDE[kind]
        outer = _segment("cylinder", "up", dims)
        inside = _segment(inner, apex if inner == "cone" else "up", dims)
        if inside.r is None:
            # A cone or a ball fitting the cylinder shares its radius.
            inside = inside.model_copy(update={"r": outer.r})
        return RoundFigure(
            arrangement="inside",
            bodies=[RoundBody(segments=[outer]), RoundBody(segments=[inside])],
            unit=unit,
        )
    if kind.startswith("recast_"):
        parts = kind.removeprefix("recast_").split("_")
        source, target, ring = parts[0], parts[1], "ring" in parts
        first = RoundBody(segments=[_segment(source, "up", _own(dims, source))])
        second = RoundBody(
            segments=[_segment(target, "up", _own(dims, target))],
            collars=(
                [
                    RoundCollar(
                        kind="ring",
                        on=0,
                        from_top=0.0,
                        h=_value(dims, "ring.h"),
                        r_out=_value(dims, "ring.r_out"),
                    )
                ]
                if ring
                else []
            ),
        )
        return RoundFigure(
            arrangement="side_by_side", bodies=[first, second], arrow=True, unit=unit
        )
    if (
        kind not in ROUND_KIND_PARTS
        and kind.removesuffix("_band").removesuffix("_above") not in _STACKS
    ):
        return None
    body = _body(kind, dims)
    return RoundFigure(bodies=[body], unit=unit) if body else None


def _own(dims: dict[str, str], solid: str) -> dict[str, str]:
    """The lengths of one of two recast solids (each solid names its own)."""
    prefix = "sphere" if solid == "hemisphere" else solid
    return {
        key: value
        for key, value in dims.items()
        if key.startswith(f"{prefix}.") or key.startswith(f"{solid}.")
    }
