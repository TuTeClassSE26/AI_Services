"""Plane constructions (named points, segments, circles and their relations)."""

from __future__ import annotations

import math

from app.schemas.stem_visual import (
    LabelElement,
    PointElement,
    PolylineElement,
    ProblemData,
    RightAngleMarkerElement,
    SegmentElement,
    SegmentObject,
    TypedSpecElement,
    ViewportLayout,
)


def _plane_construction_elements(problem_data: ProblemData) -> list[TypedSpecElement]:
    """Spec primitives for a solved plane construction (math.plane_construction)."""
    from app.services.stem_visual.templates.plane_construction import (
        layout_plane_figure,
        safe_id,
    )

    assert problem_data.plane_construction is not None
    figure = layout_plane_figure(
        problem_data.plane_construction, hidden_claims=problem_data.plane_claims
    )
    points = figure.points
    given_segments = [
        obj.endpoints for obj in problem_data.objects if isinstance(obj, SegmentObject)
    ]
    constraint_ids = {c.id for c in problem_data.constraints}

    def on_segment(name: str, a: str, b: str) -> bool:
        if name in (a, b):
            return True
        (px, py), (ax, ay), (bx, by) = points[name], points[a], points[b]
        cross = (bx - ax) * (py - ay) - (by - ay) * (px - ax)
        length = math.hypot(bx - ax, by - ay)
        if length < 1e-6 or abs(cross) / length > 0.5:
            return False
        t = ((px - ax) * (bx - ax) + (py - ay) * (by - ay)) / (length * length)
        return 0 < t < 1

    out: list[TypedSpecElement] = []
    for name, (x, y) in points.items():
        out.append(
            PointElement(
                id=f"p_{safe_id(name)}", x=x, y=y, label=None, bindings=(name,)
            )
        )
    piece_ids: dict[frozenset[str], str] = {}
    for a, b, style in figure.pieces:
        piece_id = f"s_{safe_id(a)}_{safe_id(b)}"
        piece_ids[frozenset((a, b))] = piece_id
        bindings = tuple(
            f"{ga}{gb}"
            for ga, gb in given_segments
            if on_segment(a, ga, gb) and on_segment(b, ga, gb)
        )
        out.append(
            SegmentElement(
                id=piece_id,
                from_point=f"p_{safe_id(a)}",
                to_point=f"p_{safe_id(b)}",
                style="dashed" if style == "dashed" else "solid",
                bindings=bindings,
            )
        )
    for key, polyline in figure.circles:
        out.append(PolylineElement(id=f"circle_{safe_id(key)}", points=polyline))
    for vertex, arm1, arm2 in figure.right_markers:
        out.append(
            RightAngleMarkerElement(
                id=f"ram_{safe_id(vertex)}_{safe_id(arm1)}_{safe_id(arm2)}",
                vertex=f"p_{safe_id(vertex)}",
                arm1=piece_ids[frozenset((vertex, arm1))],
                arm2=piece_ids[frozenset((vertex, arm2))],
            )
        )
    for key, arc in figure.arcs:
        binding = f"ANG_{key}"
        out.append(
            PolylineElement(
                id=f"arc_{key}",
                points=arc,
                bindings=(binding,) if binding in constraint_ids else (),
            )
        )
    for label in figure.labels:
        bindings = ()
        if label.binding and (
            label.binding in constraint_ids
            or not label.binding.startswith(("LEN_", "ANG_"))
        ):
            bindings = (label.binding,)
        out.append(
            LabelElement(
                id=label.key, text=label.text, x=label.x, y=label.y, bindings=bindings
            )
        )
    return out


_Coords = tuple[tuple[float, float], ...]


def build_plane_construction(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a plane construction figure."""
    assert (
        problem_data.domain == "math.plane_construction"
        and problem_data.plane_construction is not None
    )
    elements.extend(_plane_construction_elements(problem_data))
