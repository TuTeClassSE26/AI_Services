"""Textbook layout of described figures: labels off the strokes, readable solids, clean Oxyz axes."""

from __future__ import annotations

import math
from types import SimpleNamespace

from app.schemas.stem_visual import (
    LabelElement,
    PointElement,
    PolylineElement,
    ScaleMode,
    VisualType,
)
from app.services.figure_ir.labels import segment_rect_distance, text_size
from app.services.figure_ir.models import FigureIR
from app.services.figure_ir.render import render_ir
from app.services.stem_visual import spec_generator


def _render(data: dict):  # type: ignore[no-untyped-def]
    return render_ir(FigureIR.model_validate(data))


def _labels(canvas) -> list[LabelElement]:  # type: ignore[no-untyped-def]
    return [e for e in canvas.elements if isinstance(e, LabelElement)]


def _box(label: LabelElement) -> tuple[float, float, float, float]:
    w, h = text_size(label.text)
    return (label.x - w / 2, label.y - h / 2, label.x + w / 2, label.y + h / 2)


def _strokes(canvas, prefix: str = "curve_"):  # type: ignore[no-untyped-def]
    return [
        (a, b)
        for e in canvas.elements
        if isinstance(e, PolylineElement) and e.id.startswith(prefix)
        for a, b in zip(e.points, e.points[1:], strict=False)
    ]


BOX = {
    "kind": "solid",
    "solid": {
        "kind": "box",
        "base": "rectangle",
        "base_vertices": ["A", "B", "C", "D"],
        "top_vertices": ["A'", "B'", "C'", "D'"],
        "lengths": [
            {"edge": "AB", "value": 5},
            {"edge": "AD", "value": 3},
            {"edge": "AA'", "value": 4},
        ],
    },
}
PYRAMID_SA_PERPENDICULAR = {
    "kind": "solid",
    "solid": {
        "kind": "pyramid",
        "base": "right_triangle",
        "base_vertices": ["A", "B", "C"],
        "right_at": "B",
        "apex": "S",
        "apex_over": "vertex",
        "apex_ref": "A",
        "lengths": [
            {"edge": "AB", "value": 3},
            {"edge": "BC", "value": 4},
            {"edge": "SA", "value": 5},
        ],
        "points": [
            {"name": "H", "kind": "foot", "of": ["A", "S", "B"]},
            {"name": "K", "kind": "foot", "of": ["A", "S", "C"]},
        ],
        "segments": ["AH", "AK", "HK"],
    },
}


def test_names_and_lengths_of_a_box_touch_no_edge_and_no_other_label() -> None:
    canvas = _render(BOX)
    labels = _labels(canvas)
    strokes = _strokes(canvas)
    for label in labels:
        assert all(
            segment_rect_distance(a, b, _box(label)) > 0 for a, b in strokes
        ), label.text
    for i, first in enumerate(labels):
        for second in labels[i + 1 :]:
            r, s = _box(first), _box(second)
            assert min(r[2], s[2]) <= max(r[0], s[0]) or min(r[3], s[3]) <= max(
                r[1], s[1]
            ), (first.text, second.text)


def test_a_length_stays_beside_its_own_edge() -> None:
    canvas = _render(BOX)
    ab = next(label for label in _labels(canvas) if label.text == "5 cm")
    a, b = canvas.points["A"], canvas.points["B"]
    middle = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    assert math.dist((ab.x, ab.y), middle) < 60


def test_an_edge_perpendicular_to_a_triangle_base_is_drawn_upright_and_in_front() -> (
    None
):
    canvas = _render(PYRAMID_SA_PERPENDICULAR)
    s, a, b, c = (canvas.points[n] for n in "SABC")
    assert abs(s[0] - a[0]) < 1e-6  # SA stays vertical
    solid = {
        e.id
        for e in canvas.elements
        if isinstance(e, PolylineElement) and e.style == "solid"
    }
    assert "curve_edge_AS" in solid  # and is seen, not hidden behind the solid
    # A, B and C are spread apart on the page.
    assert min(math.dist(p, q) for p, q in ((a, b), (b, c), (a, c))) > 80


def test_oxyz_point_with_coordinates_gets_dashed_guides_to_each_axis() -> None:
    canvas = _render(
        {
            "kind": "oxyz",
            "oxyz": {
                "points": [
                    {"name": "A", "x": 2, "y": 3, "z": 4},
                    {"name": "B", "x": 3, "y": 1, "z": 2},
                ]
            },
        }
    )
    guides = [
        e
        for e in canvas.elements
        if isinstance(e, PolylineElement) and e.id.startswith("curve_guide_A")
    ]
    assert len(guides) == 4 and all(e.style == "dashed" for e in guides)
    values = {e.text for e in _labels(canvas) if e.id.startswith("lbl_tick_value")}
    assert {"1", "2", "3", "4"} <= values
    # Axes start at O when nothing lies on their negative side: no stub behind O.
    assert any(e.text == "O" for e in _labels(canvas))
    assert not any(e.id.startswith("curve_axis_back") for e in canvas.elements)


def test_oxyz_points_at_unreadable_spots_get_no_guides() -> None:
    canvas = _render(
        {
            "kind": "oxyz",
            "oxyz": {
                "points": [
                    {"name": "G", "x": 0.6667, "y": 1.3333, "z": 2},
                    {"name": "A", "x": 1, "y": 0, "z": 0},
                ]
            },
        }
    )
    assert not any(e.id.startswith("curve_guide") for e in canvas.elements)


def test_oxyz_midpoints_and_centroids_get_no_guides() -> None:
    """D, the midpoint of BC, is worked out in the solution: no guide gives it away."""
    canvas = _render(
        {
            "kind": "oxyz",
            "oxyz": {
                "points": [
                    {"name": "A", "x": 1, "y": 0, "z": 2},
                    {"name": "B", "x": 0, "y": 3, "z": 1},
                    {"name": "C", "x": 2, "y": 1, "z": 0},
                    {"name": "D", "x": 1, "y": 2, "z": 0.5},
                    {"name": "G", "x": 1, "y": 4 / 3, "z": 1},
                ],
                "polygons": ["ABC"],
            },
        }
    )
    guided = {
        e.id.split("_")[2] for e in canvas.elements if e.id.startswith("curve_guide_")
    }
    assert guided == {"A", "B", "C"}
    assert "0,5" not in {
        e.text for e in _labels(canvas) if e.id.startswith("lbl_tick_value")
    }


def test_names_written_in_parentheses_are_not_doubled() -> None:
    canvas = _render(
        {"kind": "oxy", "oxy": {"circles": [{"name": "(C)", "cx": 0, "cy": 0, "r": 2}]}}
    )
    texts = [e.text for e in _labels(canvas)]
    assert "(C)" in texts and "((C))" not in texts


async def test_axes_of_a_described_figure_are_named_once(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    canvas = _render(
        {"kind": "oxyz", "oxyz": {"points": [{"name": "A", "x": 2, "y": 3, "z": 4}]}}
    )
    monkeypatch.setattr(
        spec_generator,
        "build_elements",
        lambda problem, out, layout: out.extend(canvas.elements),
    )
    problem = SimpleNamespace(problem_version=1)
    requirement = SimpleNamespace(
        visual_type=VisualType.GEOMETRY_2D, scale_mode=ScaleMode.ILLUSTRATIVE
    )
    result = await spec_generator.RuleBasedSpecGenerator().generate_spec(problem, requirement)  # type: ignore[arg-type]
    assert result.spec is not None
    texts = [e.text for e in result.spec.elements if isinstance(e, LabelElement)]
    # The renderer names each axis at its arrowhead; nothing adds a second arrow or name.
    assert texts.count("x") == 1 and texts.count("y") == 1 and texts.count("z") == 1
    assert not any(
        isinstance(e, PointElement) and e.id.startswith("p_axis_")
        for e in result.spec.elements
    )


def _point_line_gap(p, a, b) -> float:  # type: ignore[no-untyped-def]
    vx, vy = b[0] - a[0], b[1] - a[1]
    t = max(
        0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / (vx * vx + vy * vy))
    )
    return math.dist(p, (a[0] + t * vx, a[1] + t * vy))


def test_oxyz_view_keeps_a_side_off_the_origin() -> None:
    """A(1; 0; 2), C(2; 1; 0): in the fixed textbook view AC runs through O on the page."""
    canvas = _render(
        {
            "kind": "oxyz",
            "oxyz": {
                "points": [
                    {"name": "A", "x": 1, "y": 0, "z": 2},
                    {"name": "B", "x": 0, "y": 3, "z": 1},
                    {"name": "C", "x": 2, "y": 1, "z": 0},
                ],
                "polygons": ["ABC"],
            },
        }
    )
    origin = next(
        e
        for e in canvas.elements
        if isinstance(e, PolylineElement) and e.id == "curve_axis_x"
    ).points[0]
    assert _point_line_gap(origin, canvas.points["A"], canvas.points["C"]) > 15


def test_oxyz_planes_show_their_axis_cuts_and_points_their_coordinates() -> None:
    canvas = _render(
        {
            "kind": "oxyz",
            "oxyz": {
                "points": [
                    {"name": "A", "x": 2, "y": 1, "z": 1},
                    {"name": "B", "x": 1, "y": 3, "z": 0},
                    {"name": "C", "x": 4, "y": 2, "z": 0},
                    {"name": "D", "x": 3, "y": 2, "z": 4},
                ],
                "polygons": ["ABC"],
                "planes": [{"name": "P", "a": 1, "b": 1, "c": 1, "d": -6}],
                "lines": [
                    {"name": "d", "x0": 6, "y0": 0, "z0": 0, "u": 12, "v": -3, "w": -9}
                ],
            },
        }
    )
    texts = {e.text for e in _labels(canvas)}
    # With a plane and a line no guides: the coordinates are written beside the names.
    assert {"A(2; 1; 1)", "B(1; 3; 0)", "C(4; 2; 0)", "D(3; 2; 4)"} <= texts
    assert not any(e.id.startswith("curve_guide") for e in canvas.elements)
    # (P) is read off where it cuts the axes.
    assert "6" in {e.text for e in _labels(canvas) if e.id.startswith("lbl_tick_value")}
    # The line stays within the figure instead of running off past the axes.
    line = next(
        e
        for e in canvas.elements
        if isinstance(e, PolylineElement) and e.id.startswith("curve_line3")
    )
    assert all(40 <= x <= 760 and 30 <= y <= 570 for x, y in line.points)


def test_oxy_midpoint_gets_equal_marks_and_axis_point_keeps_its_number() -> None:
    canvas = _render(
        {
            "kind": "oxy",
            "oxy": {
                "points": [
                    {"name": "A", "x": 1, "y": 0},
                    {"name": "B", "x": 3, "y": 2},
                    {"name": "I", "x": 2, "y": 1},
                ],
                "segments": ["AB"],
            },
        }
    )
    assert sum(e.id.startswith("curve_equal_I") for e in canvas.elements) == 2
    # A sits on the x-axis: its name goes above, the axis number 1 stays below.
    ticks = {e.text for e in _labels(canvas) if e.id.startswith("lbl_tick_x")}
    assert "1" in ticks
    name = next(e for e in _labels(canvas) if e.id == "pt_A")
    assert name.y < canvas.points["A"][1]


def test_oxyz_plane_and_line_keep_the_guides_of_a_few_points() -> None:
    """Textbook style: points are read off dashed guides to the axes, not off captions."""
    canvas = _render(
        {
            "kind": "oxyz",
            "oxyz": {
                "points": [
                    {"name": "A", "x": 1, "y": 2, "z": 3},
                    {"name": "M", "x": 2, "y": 1, "z": 0},
                ],
                "planes": [{"name": "P", "a": 1, "b": -1, "c": 1, "d": -4}],
                "lines": [
                    {"name": "d", "x0": 1, "y0": 2, "z0": 3, "u": -1, "v": 4, "w": 4}
                ],
            },
        }
    )
    assert any(e.id.startswith("curve_guide_A") for e in canvas.elements)
    assert not any("(" in e.text for e in _labels(canvas) if e.id.startswith("pt_"))
