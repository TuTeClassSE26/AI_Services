"""Figures drawn from a description (figure_ir) and arbitrary tetrahedron sections."""

from __future__ import annotations

from app.schemas.stem_visual import (
    PointElement,
    PolylineElement,
    ProblemData,
    TypedSpecElement,
    ViewportLayout,
)


def build_figure_ir(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a figure ir figure."""
    assert problem_data.domain == "math.figure_ir" and problem_data.figure_ir
    from app.services.figure_ir.models import FigureIR
    from app.services.figure_ir.render import render_ir

    elements.extend(
        render_ir(FigureIR.model_validate_json(problem_data.figure_ir)).elements
    )


def build_arbitrary_section(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a arbitrary section figure."""
    assert (
        problem_data.domain == "math.arbitrary_section"
        and problem_data.arbitrary_section is not None
    )
    from app.services.stem_visual.templates.arbitrary_section import (
        section_polygon,
    )

    coords, polygon = section_polygon(problem_data.arbitrary_section)
    vertices = problem_data.arbitrary_section[:4]
    for i in range(4):
        for j in range(i + 1, 4):
            a, b = vertices[i], vertices[j]
            elements.append(
                PolylineElement(
                    id=f"curve_edge_{i}_{j}",
                    points=(coords[a], coords[b]),
                    style="dashed" if i == 0 and j == 3 else "solid",
                )
            )
    elements.append(PolylineElement(id="curve_section", points=polygon))
    for name, (x, y) in coords.items():
        elements.append(
            PointElement(id=f"p_{name}", x=x, y=y, label=name, bindings=(name,))
        )
