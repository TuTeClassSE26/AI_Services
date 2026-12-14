"""Draw a figure description: one generic renderer per family."""

from __future__ import annotations

from app.services.figure_ir.draw import Canvas
from app.services.figure_ir.models import FigureIR


def render_ir(ir: FigureIR) -> Canvas:
    """The canvas of a description (raises ValueError when it has no body)."""
    body = ir.body()
    if body is None:
        raise ValueError(f"Figure description has no {ir.kind} part")
    if ir.kind == "round":
        from app.services.figure_ir.render_round import render_round

        return render_round(body)  # type: ignore[arg-type]
    if ir.kind == "solid":
        from app.services.figure_ir.render_solid import render_solid

        return render_solid(body)  # type: ignore[arg-type]
    if ir.kind == "oxy":
        from app.services.figure_ir.render_coords import render_oxy

        return render_oxy(body)  # type: ignore[arg-type]
    if ir.kind == "oxyz":
        from app.services.figure_ir.render_coords import render_oxyz

        return render_oxyz(body)  # type: ignore[arg-type]
    from app.services.figure_ir.render_graph import render_graph

    return render_graph(body)  # type: ignore[arg-type]


def point_names(ir: FigureIR) -> tuple[str, ...]:
    """Names of the points the figure shows (the problem's point objects)."""
    return tuple(render_ir(ir).points)
