"""Renderer for graphs of functions and the regions between them (areas, integrals)."""

from __future__ import annotations

from app.services.figure_ir.codec import fmt
from app.services.figure_ir.draw import Canvas, Fit
from app.services.figure_ir.graph_math import compile_expression
from app.services.figure_ir.models import GraphFigure
from app.services.figure_ir.render_coords import draw_axes

_SAMPLES = 240


def _x_range(figure: GraphFigure) -> tuple[float, float]:
    xs = list(figure.vertical_lines) + [p.x for p in figure.points]
    if figure.shade:
        xs += [figure.shade.from_x, figure.shade.to_x]
    low = (
        figure.x_min
        if figure.x_min is not None
        else (min(xs + [0.0]) - 1.5 if xs else -3.5)
    )
    high = (
        figure.x_max
        if figure.x_max is not None
        else (max(xs + [0.0]) + 1.5 if xs else 3.5)
    )
    if high - low < 2:
        low, high = low - 1, high + 1
    return low, high


def render_graph(figure: GraphFigure) -> Canvas:
    """Draw the graphs, shade the region and mark the bounds."""
    canvas = Canvas()
    low, high = _x_range(figure)
    functions = [compile_expression(f.expr) for f in figure.functions]
    samples: list[list[tuple[float, float | None]]] = []
    for function in functions:
        row: list[tuple[float, float | None]] = []
        for i in range(_SAMPLES + 1):
            x = low + (high - low) * i / _SAMPLES
            row.append((x, function(x) if function else None))
        samples.append(row)
    values = sorted(y for row in samples for _, y in row if y is not None)
    if values:
        # Ignore the far ends of asymptotes when choosing the window.
        cut = max(0, len(values) // 20)
        y_low, y_high = values[cut], values[-1 - cut]
    else:
        y_low, y_high = -3.0, 3.0
    y_low, y_high = min(y_low, 0.0) - 1.0, max(y_high, 0.0) + 1.0
    span = y_high - y_low
    y_low, y_high = (
        (y_low - 0.05 * span, y_high + 0.05 * span)
        if span > 2
        else (y_low - 1, y_high + 1)
    )
    box = (low, y_low, high, y_high)
    fit = _AxisFit(low, high, y_low, y_high)
    draw_axes(canvas, fit, box, ticks=(high - low) <= 16 and (y_high - y_low) <= 24)
    for index, row in enumerate(samples):
        piece: list[tuple[float, float]] = []
        previous: float | None = None
        for x, y in row:
            broken = (
                y is None
                or not (y_low <= y <= y_high)
                or (previous is not None and abs(y - previous) > 0.6 * (y_high - y_low))
            )
            if broken:
                if len(piece) >= 2:
                    canvas.path([fit(*p) for p in piece], name=f"graph{index}")
                piece = []
                previous = y
                continue
            piece.append((x, y))  # type: ignore[arg-type]
            previous = y
        if len(piece) >= 2:
            canvas.path([fit(*p) for p in piece], name=f"graph{index}")
        visible = [(x, y) for x, y in row if y is not None and y_low < y < y_high]
        if visible:
            x, y = visible[int(len(visible) * 0.88)]
            sx, sy = fit(x, y)
            canvas.text(
                f"({figure.functions[index].name})", sx + 22, sy - 14, "graph_name"
            )
    if figure.shade is not None and functions[figure.shade.upper] is not None:
        shade = figure.shade
        upper = functions[shade.upper]
        lower = functions[shade.lower] if shade.lower is not None else None
        top: list[tuple[float, float]] = []
        bottom: list[tuple[float, float]] = []
        steps = 80
        for i in range(steps + 1):
            x = shade.from_x + (shade.to_x - shade.from_x) * i / steps
            first = upper(x) if upper else None
            second = lower(x) if lower else 0.0
            if first is None or second is None:
                continue
            first = min(max(first, y_low), y_high)
            second = min(max(second, y_low), y_high)
            top.append(fit(x, first))
            bottom.append(fit(x, second))
        if len(top) >= 2:
            canvas.hatch(top + bottom[::-1])
            canvas.line(top[0], bottom[0], name="bound")
            canvas.line(top[-1], bottom[-1], name="bound")
        for x in (shade.from_x, shade.to_x):
            if x:
                sx, sy = fit(x, 0)
                canvas.text(fmt(x), sx, sy + 16 if sy < 540 else sy - 14, "bound_x")
    for x in figure.vertical_lines:
        canvas.line(fit(x, y_low), fit(x, y_high), "dashed", "vertical")
        sx, _ = fit(x, y_high)
        canvas.text(f"x = {fmt(x)}", sx + 26, fit(x, y_high)[1] + 12, "vertical_name")
    for point in figure.points:
        if y_low <= point.y <= y_high and low <= point.x <= high:
            sx, sy = fit(point.x, point.y)
            canvas.point(point.name, sx, sy, away=(sx - 8, sy + 10))
            ax, ay = fit(point.x, 0)
            if abs(point.y) > 1e-9:
                canvas.line((sx, sy), (ax, ay), "dashed", "drop")
    canvas.drop_ticks_near_points()
    return canvas


class _AxisFit(Fit):
    """Separate x and y scales (a graph need not keep proportions)."""

    def __init__(self, x0: float, x1: float, y0: float, y1: float) -> None:
        self.x0, self.x1, self.y0, self.y1 = x0, x1, y0, y1
        self.sx = 640 / (x1 - x0)
        self.sy = 480 / (y1 - y0)
        ratio = self.sx / self.sy
        if ratio > 3:
            self.sx = self.sy * 3
        elif ratio < 1 / 3:
            self.sy = self.sx * 3
        self.scale = min(self.sx, self.sy)
        self.ox = 400 - (x1 - x0) * self.sx / 2
        self.oy = 300 - (y1 - y0) * self.sy / 2

    def __call__(self, x: float, y: float) -> tuple[float, float]:
        return (self.ox + (x - self.x0) * self.sx, self.oy + (self.y1 - y) * self.sy)
