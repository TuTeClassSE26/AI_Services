"""Exact coordinates of the named points of a figure, for checking a keyed answer.

A figure fixes its points only when its data fix them: a plane construction is solved
step by step (points placed by a free choice are left out), a pyramid or prism is built
from its lengths only when every length the builder needs is given, and coordinate
figures state their points. A point whose position the drawing chose is never returned,
so a check against it can only be skipped, never wrong.
"""

from __future__ import annotations

from app.services.figure_ir.check import split_points
from app.services.figure_ir.codec import decode
from app.services.figure_ir.models import CoordPoint, OxyFigure, OxyzFigure, SolidFigure
from app.services.figure_ir.render_solid import build_solid
from app.services.stem_visual.templates.coordinate import solved_coordinate_points
from app.services.stem_visual.templates.plane_construction import (
    ConstructionError,
    run_construction,
)

Coordinates = tuple[float, ...]


def _lengths(figure: SolidFigure) -> set[frozenset[str]]:
    return {frozenset(split_points(item.edge)) for item in figure.lengths}


def _has(lengths: set[frozenset[str]], a: str, b: str) -> bool:
    return frozenset((a, b)) in lengths


def _base_is_fixed(figure: SolidFigure, lengths: set[frozenset[str]]) -> bool:
    names = figure.base_vertices
    if figure.base == "square":
        return any(
            _has(lengths, names[i], names[(i + 1) % 4]) for i in range(4)
        ) or any(_has(lengths, names[i], names[i + 2]) for i in range(2))
    if figure.base == "rectangle":
        return (
            _has(lengths, names[0], names[1]) or _has(lengths, names[2], names[3])
        ) and (_has(lengths, names[1], names[2]) or _has(lengths, names[0], names[3]))
    if figure.base == "equilateral_triangle":
        return any(_has(lengths, names[i], names[(i + 1) % 3]) for i in range(3))
    # The builder puts the right angle (or the apex of an isosceles base) at right_at,
    # or at the first vertex when right_at is not a base vertex.
    corner = figure.right_at if figure.right_at in names else names[0]
    others = [name for name in names[:3] if name != corner]
    if figure.base == "right_triangle":
        return all(_has(lengths, corner, other) for other in others)
    if figure.base == "isosceles_triangle":
        leg = any(_has(lengths, corner, other) for other in others)
        return leg and _has(lengths, others[0], others[1])
    if figure.base == "triangle":
        return all(_has(lengths, names[i], names[(i + 1) % 3]) for i in range(3))
    # Rhombus, parallelogram and trapezoid are drawn with an assumed angle or depth.
    return False


def _height_is_fixed(figure: SolidFigure, lengths: set[frozenset[str]]) -> bool:
    if figure.height is not None:
        return True
    if figure.kind in ("pyramid", "tetrahedron"):
        apex = figure.apex or ("S" if figure.kind == "pyramid" else "D")
        if figure.apex_over == "vertex" and figure.apex_ref:
            return _has(lengths, apex, figure.apex_ref)
        # A lateral edge fixes the height only over the centre of the base.
        return figure.apex_over == "center" and any(
            _has(lengths, apex, name) for name in figure.base_vertices
        )
    if figure.kind == "cube":
        return True
    return any(
        _has(lengths, base, top)
        for base, top in zip(figure.base_vertices, figure.top_vertices, strict=False)
    )


def solid_is_fixed(figure: SolidFigure) -> bool:
    """Whether the lengths of a solid determine it (nothing is drawn with a default).

    Args:
        figure: A pyramid, prism, box, cube or tetrahedron description.

    Returns:
        True when the base and the height follow from the given data.
    """
    if figure.oblique:
        return False
    lengths = _lengths(figure)
    return _base_is_fixed(figure, lengths) and _height_is_fixed(figure, lengths)


def _solid_points(figure: SolidFigure) -> dict[str, Coordinates] | None:
    if not solid_is_fixed(figure):
        return None
    points, _ = build_solid(figure)
    # An on-segment point without its ratio is placed at the middle by default.
    guessed = {
        point.name
        for point in figure.points
        if point.kind == "on_segment" and not point.ratio
    }
    return {name: tuple(value) for name, value in points.items() if name not in guessed}


def _coordinate_points(figure: OxyFigure | OxyzFigure) -> dict[str, Coordinates]:
    found: dict[str, Coordinates] = {}
    for point in figure.points:
        found[point.name] = (
            (point.x, point.y)
            if isinstance(point, CoordPoint)
            else (point.x, point.y, point.z)
        )
    if isinstance(figure, OxyFigure):
        for circle in figure.circles:
            if circle.center_name:
                found.setdefault(circle.center_name, (circle.cx, circle.cy))
    else:
        for sphere in figure.spheres:
            found.setdefault(sphere.center_name, (sphere.cx, sphere.cy, sphere.cz))
    return found


def figure_points(figure_source: str | None) -> dict[str, Coordinates] | None:
    """Coordinates of the points that the data of a figure fix.

    Args:
        figure_source: A plane construction, or a figure source carrying a description.

    Returns:
        Point name -> coordinates (2 or 3 numbers); None when the figure cannot be solved,
        is stated with a symbolic length (R), or has no points.
    """
    if not figure_source:
        return None
    ir = decode(figure_source)
    if ir is not None:
        body = ir.body()
        if isinstance(body, SolidFigure):
            return _solid_points(body)
        if isinstance(body, (OxyFigure, OxyzFigure)):
            return _coordinate_points(body) or None
        return None
    try:
        state, _ = run_construction(figure_source)
    except (ConstructionError, ArithmeticError, ValueError, KeyError, IndexError):
        # Points given by coordinates (Oxy/Oxyz wording) and the points built from them.
        return solved_coordinate_points(figure_source) or None
    if state.symbolic:
        return None
    solved = {
        name: tuple(value)
        for name, value in state.points.items()
        if name not in state.free_points
    }
    return solved or solved_coordinate_points(figure_source) or None
