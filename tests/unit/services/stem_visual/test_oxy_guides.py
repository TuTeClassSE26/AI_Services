"""Dashed guides from the points of an Oxy figure to the axes."""

from __future__ import annotations

from app.services.figure_ir.models import CoordPoint, FigureIR, OxyFigure, OxyLine
from app.services.figure_ir.render import render_ir


def _guides(points: list[tuple[str, float, float]], **extra: object) -> set[str]:
    figure = OxyFigure(
        axes=True,
        points=[CoordPoint(name=name, x=x, y=y) for name, x, y in points],
        **extra,
    )
    canvas = render_ir(FigureIR(kind="oxy", oxy=figure))
    return {
        binding
        for element in canvas.elements
        for binding in element.bindings
        if binding.startswith("guide_")
    }


def test_triangle_with_midpoint_and_reflection_gets_guides() -> None:
    # Five points (A, B, C, the midpoint M and the reflection E) used to get none.
    guides = _guides(
        [("A", 1, 2), ("B", 4, 6), ("C", 5, 1), ("M", 4.5, 3.5), ("E", 8, 5)],
        segments=["AB", "BC", "CA", "AE"],
    )
    assert guides == {f"guide_{name}_{axis}" for name in "ABCME" for axis in "xy"}


def test_point_at_an_unreadable_spot_gets_no_guide() -> None:
    guides = _guides([("A", 1, 2), ("B", 4, 6), ("C", 5, 1), ("H", 121 / 26, 71 / 26)])
    assert not any(name.startswith(("guide_H_",)) for name in guides)
    assert "guide_A_x" in guides


def test_point_on_an_axis_gets_no_guide() -> None:
    # A guide from A(3; 0) to the y-axis would run along the x-axis and dash it from O to A.
    guides = _guides([("A", 3, 0), ("B", 0, 2), ("C", 3, 2)])
    assert not any(name.startswith(("guide_A_", "guide_B_")) for name in guides)
    assert {"guide_C_x", "guide_C_y"} <= guides


def test_shorter_guide_on_the_same_line_is_left_out() -> None:
    guides = _guides([("A", 2, 1), ("B", 2, 5)])
    assert "guide_B_x" in guides and "guide_A_x" not in guides
    assert {"guide_A_y", "guide_B_y"} <= guides


def test_many_points_get_no_guides() -> None:
    many = [(chr(65 + i), i + 1, i % 3 + 1) for i in range(7)]
    assert _guides(many) == set()


def test_a_line_keeps_the_guides_of_the_points() -> None:
    # B(3; 2) on the line d is read off the axes as before: the line does not show its coordinates.
    with_line = _guides(
        [("A", 1, 0), ("B", 3, 2)], lines=[OxyLine(name="d", a=2, b=-1, c=-4)]
    )
    assert with_line == {"guide_B_x", "guide_B_y"}
