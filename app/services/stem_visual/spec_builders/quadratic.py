"""Shared view and sign-scaffold of a quadratic graph."""

from __future__ import annotations

import math

from app.schemas.stem_visual import (
    LabelElement,
    PointElement,
    PolylineElement,
    SegmentElement,
    TypedSpecElement,
)


def _quadratic_graph_sign_scaffold(
    coefficients: tuple[float, float, float],
    graph_requested: bool,
    number_line_requested: bool,
) -> list[TypedSpecElement]:
    """Show the given quadratic and boundary conventions without solving the sign intervals."""
    a, b, c = coefficients
    delta = b * b - 4 * a * c
    roots = (
        sorted(((-b - math.sqrt(delta)) / (2 * a), (-b + math.sqrt(delta)) / (2 * a)))
        if delta > 1e-9
        else ([-b / (2 * a)] if abs(delta) <= 1e-9 else [])
    )
    vertex_x = -b / (2 * a)
    vertex_y = a * vertex_x * vertex_x + b * vertex_x + c
    elements: list[TypedSpecElement] = []

    if graph_requested:
        low = min(0.0, vertex_x - 1.5, roots[0] - 0.8 if roots else vertex_x - 1.5)
        high = max(3.0, vertex_x + 1.5, roots[-1] + 0.8 if roots else vertex_x + 1.5)
        scale_x = 300.0 / (high - low)
        origin_x, origin_y = 100.0 - low * scale_x, 245.0
        sample_values = [a * x * x + b * x + c for x in (low, high, vertex_x, 0.0)]
        scale_y = min(40.0, 155.0 / max(abs(y) for y in sample_values + [1.0]))

        def screen(x: float, y: float) -> tuple[float, float]:
            return round(origin_x + x * scale_x, 2), round(origin_y - y * scale_y, 2)

        for name, start, end in (
            ("x", (70.0, origin_y), (435.0, origin_y)),
            ("y", (origin_x, 410.0), (origin_x, 65.0)),
        ):
            elements.extend(
                (
                    PointElement(
                        id=f"p_graph_{name}_start",
                        x=start[0],
                        y=start[1],
                        visible=False,
                    ),
                    PointElement(
                        id=f"p_graph_{name}_end", x=end[0], y=end[1], visible=False
                    ),
                    SegmentElement(
                        id=f"s_graph_axis_{name}",
                        from_point=f"p_graph_{name}_start",
                        to_point=f"p_graph_{name}_end",
                        arrow_end=True,
                    ),
                )
            )
        elements.extend(
            (
                LabelElement(id="lbl_graph_x", text="x", x=447.0, y=origin_y + 12),
                LabelElement(id="lbl_graph_y", text="y", x=origin_x + 12, y=57.0),
                LabelElement(
                    id="lbl_graph_origin", text="O", x=origin_x - 13, y=origin_y + 15
                ),
                PolylineElement(
                    id="curve_symmetry",
                    style="dashed",
                    points=(
                        (screen(vertex_x, 0)[0], 75.0),
                        (screen(vertex_x, 0)[0], 410.0),
                    ),
                ),
                LabelElement(
                    id="lbl_symmetry", text="d", x=screen(vertex_x, 0)[0] + 12, y=78.0
                ),
                PolylineElement(
                    id="curve_parabola",
                    points=tuple(
                        screen(x, a * x * x + b * x + c)
                        for x in (low + (high - low) * i / 100 for i in range(101))
                    ),
                ),
                PointElement(
                    id="p_graph_vertex",
                    x=screen(vertex_x, vertex_y)[0],
                    y=screen(vertex_x, vertex_y)[1],
                    label="I",
                ),
            )
        )
        for index, root in enumerate(roots, 1):
            px, py = screen(root, 0.0)
            elements.append(
                PointElement(id=f"p_graph_root_{index}", x=px, y=py, label=f"x{index}")
            )

    if number_line_requested:
        for row, (heading, y) in enumerate(
            (("f(x)>0", 155.0), ("f(x)<0", 270.0), ("f(x)=0", 385.0)), 1
        ):
            elements.append(
                LabelElement(
                    id=f"lbl_number_row_{row}", text=heading, x=505.0, y=y - 25.0
                )
            )
            elements.extend(
                (
                    PointElement(
                        id=f"p_number_{row}_start", x=540.0, y=y, visible=False
                    ),
                    PointElement(id=f"p_number_{row}_end", x=745.0, y=y, visible=False),
                    SegmentElement(
                        id=f"s_number_{row}",
                        from_point=f"p_number_{row}_start",
                        to_point=f"p_number_{row}_end",
                        arrow_end=True,
                    ),
                )
            )
            for index, _ in enumerate(roots, 1):
                x = 605.0 if index == 1 else 685.0
                if row == 3:
                    elements.append(
                        PointElement(
                            id=f"p_number_{row}_boundary_{index}",
                            x=x,
                            y=y,
                            visible=True,
                        )
                    )
                else:
                    elements.append(
                        PolylineElement(
                            id=f"curve_number_{row}_boundary_{index}",
                            points=tuple(
                                (
                                    round(x + 5 * math.cos(2 * math.pi * j / 16), 2),
                                    round(y + 5 * math.sin(2 * math.pi * j / 16), 2),
                                )
                                for j in range(17)
                            ),
                        )
                    )
                elements.append(
                    LabelElement(
                        id=f"lbl_number_{row}_boundary_{index}",
                        text=f"x{index}",
                        x=x,
                        y=y + 18.0,
                    )
                )
    return elements


def _quadratic_graph_view(
    a: float,
    b: float,
    c: float,
    *,
    width: float = 800.0,
    height: float = 600.0,
    margin: float = 50.0,
) -> tuple[float, float, float, float, float, float, float]:
    """Fit origin and vertex into the 800x600 viewport.

    Returns ``ox, oy, scale, xlow, xhigh, ylow, yhigh`` for
    ``(ox + x * scale, oy - y * scale)``.
    """
    vertex_x = -b / (2 * a)
    vertex_y = a * vertex_x * vertex_x + b * vertex_x + c
    arm = 2.5
    xlow = min(-1.0, vertex_x - arm)
    xhigh = max(1.0, vertex_x + arm)
    samples = (
        0.0,
        vertex_y,
        c,
        a * xlow * xlow + b * xlow + c,
        a * xhigh * xhigh + b * xhigh + c,
    )
    ylow = min(samples)
    yhigh = max(samples)
    max_span = 12.0
    if yhigh - ylow > max_span:
        ylow = min(0.0, vertex_y) - 1.0
        yhigh = ylow + max_span
        if max(0.0, vertex_y) + 0.5 > yhigh:
            yhigh = max(0.0, vertex_y) + 1.0
            ylow = yhigh - max_span
    ylow -= 0.4
    yhigh += 0.4
    if yhigh <= ylow:
        yhigh = ylow + 2.0
    scale = min(
        (width - 2 * margin) / (xhigh - xlow),
        (height - 2 * margin) / (yhigh - ylow),
        80.0,
    )
    ox = margin + (0.0 - xlow) * scale
    oy = margin + (yhigh - 0.0) * scale
    return ox, oy, scale, xlow, xhigh, ylow, yhigh
