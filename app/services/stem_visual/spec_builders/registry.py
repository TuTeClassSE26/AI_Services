"""Which builder draws each problem domain.

A domain may have several builders, tried in order: the first whose guard holds draws
the figure. A new domain adds its builder here and nothing else changes.
"""

from __future__ import annotations

from collections.abc import Callable

from app.schemas.stem_visual import ProblemData, TypedSpecElement, ViewportLayout
from app.services.stem_visual.spec_builders.conics import (
    build_conic,
    build_line_circle,
    build_transformed_conic,
)
from app.services.stem_visual.spec_builders.figures import (
    build_arbitrary_section,
    build_figure_ir,
)
from app.services.stem_visual.spec_builders.graphs import (
    build_extended_graph,
    build_function_graph,
    build_piecewise_graph,
    build_quadratic_graph,
    build_rational_graph,
    build_sine_wave_graph,
)
from app.services.stem_visual.spec_builders.linear import (
    build_linear_region,
    build_linear_system,
)
from app.services.stem_visual.spec_builders.plane import (
    build_plane_construction,
)
from app.services.stem_visual.spec_builders.round import (
    build_round_schematic,
)
from app.services.stem_visual.spec_builders.schematic import (
    build_schematic_geometry,
)
from app.services.stem_visual.spec_builders.sets import (
    build_number_line,
    build_venn,
    build_venn_cardinality,
)
from app.services.stem_visual.spec_builders.tables import (
    build_rational_sign,
    build_sign_table,
    build_sign_table_with_graph,
    build_variation_table,
)
from app.services.stem_visual.spec_builders.triangle import build_triangle

Guard = Callable[[ProblemData], bool]
Builder = Callable[[ProblemData, list[TypedSpecElement], ViewportLayout], None]

BUILDERS: dict[str, tuple[tuple[Guard, Builder], ...]] = {
    "math.figure_ir": ((lambda data: bool(data.figure_ir), build_figure_ir),),
    "math.arbitrary_section": (
        (lambda data: data.arbitrary_section is not None, build_arbitrary_section),
    ),
    "math.rational_sign": (
        (lambda data: data.rational_sign is not None, build_rational_sign),
    ),
    "math.piecewise_graph": (
        (lambda data: data.piecewise_data is not None, build_piecewise_graph),
    ),
    "math.transformed_conic": (
        (lambda data: data.transformed_conic is not None, build_transformed_conic),
    ),
    "math.sign_table": (
        (
            lambda data: bool(
                data.sign_quadratic is not None
                and (data.sign_graph_requested or data.sign_number_line_requested)
            ),
            build_sign_table_with_graph,
        ),
        (lambda data: data.sign_quadratic is not None, build_sign_table),
    ),
    "math.extended_graph": (
        (
            lambda data: data.graph_rational_coefficients is not None,
            build_rational_graph,
        ),
        (
            lambda data: bool(
                data.graph_expression is not None
                and data.graph_domain_interval is not None
                and "2*sin(2*x" in data.graph_expression
                and "3.14159" in data.graph_expression
            ),
            build_sine_wave_graph,
        ),
        (lambda data: data.graph_expression is not None, build_extended_graph),
    ),
    "math.venn_cardinality": (
        (lambda data: data.venn_cardinality is not None, build_venn_cardinality),
    ),
    "math.venn": ((lambda data: data.venn_data is not None, build_venn),),
    "math.number_line": (
        (lambda data: data.number_line_data is not None, build_number_line),
    ),
    "math.line_circle": (
        (lambda data: data.line_circle_data is not None, build_line_circle),
    ),
    "math.conic": ((lambda data: data.conic_data is not None, build_conic),),
    "math.round_schematic": (
        (lambda data: data.schematic_kind is not None, build_round_schematic),
    ),
    "math.schematic_geometry": (
        (lambda data: data.schematic_kind is not None, build_schematic_geometry),
    ),
    "math.linear_system": ((lambda data: True, build_linear_system),),
    "math.linear_region": (
        (lambda data: data.linear_region is not None, build_linear_region),
    ),
    "math.function_graph": (
        (
            lambda data: bool(data.graph_function_type == "quadratic"),
            build_quadratic_graph,
        ),
        (lambda data: True, build_function_graph),
    ),
    "math.variation_table": ((lambda data: True, build_variation_table),),
    "math.plane_construction": (
        (lambda data: data.plane_construction is not None, build_plane_construction),
    ),
}


def build_elements(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Append the elements of the problem's figure, drawn by the first builder that fits.

    A triangle is drawn when no builder of the domain fits (the plane geometry default).
    """
    for guard, build in BUILDERS.get(problem_data.domain, ()):
        if guard(problem_data):
            build(problem_data, elements, layout)
            return
    build_triangle(problem_data, elements, layout)
