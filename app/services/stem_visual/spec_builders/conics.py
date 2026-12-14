"""Conics, transformed conics and a line with a circle in Oxy."""

from __future__ import annotations

import math

from app.schemas.stem_visual import (
    LabelElement,
    PointElement,
    PolylineElement,
    ProblemData,
    SegmentElement,
    TypedSpecElement,
    ViewportLayout,
)


def build_transformed_conic(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a transformed conic figure."""
    assert (
        problem_data.domain == "math.transformed_conic"
        and problem_data.transformed_conic is not None
    )
    kind, first, second, h, k, angle = problem_data.transformed_conic
    a, b = math.sqrt(first), math.sqrt(second)
    theta = math.radians(angle)

    def transformed(u, v):
        return (
            h + u * math.cos(theta) - v * math.sin(theta),
            k + u * math.sin(theta) + v * math.cos(theta),
        )

    branches = []
    if kind == "ellipse":
        branches.append(
            [
                transformed(
                    a * math.cos(2 * math.pi * i / 100),
                    b * math.sin(2 * math.pi * i / 100),
                )
                for i in range(101)
            ]
        )
    else:
        for side in (-1, 1):
            branches.append(
                [
                    transformed(
                        side * a * math.cosh(-1.3 + 2.6 * i / 80),
                        b * math.sinh(-1.3 + 2.6 * i / 80),
                    )
                    for i in range(81)
                ]
            )
    extent = max(
        1,
        *(abs(v) for branch in branches for point in branch for v in point),
        abs(h),
        abs(k),
    )
    scale = min(250 / extent, 80)
    elements.append(PointElement(id="p_O", x=400, y=300, label="O", bindings=("O",)))
    elements.append(PolylineElement(id="curve_axis_x", points=((100, 300), (700, 300))))
    elements.append(PolylineElement(id="curve_axis_y", points=((400, 540), (400, 60))))
    for index, branch in enumerate(branches):
        elements.append(
            PolylineElement(
                id=f"curve_conic_{index}",
                points=tuple(
                    (round(400 + x * scale, 2), round(300 - y * scale, 2))
                    for x, y in branch
                ),
            )
        )
    elements.append(
        PointElement(
            id="p_center",
            x=400 + h * scale,
            y=300 - k * scale,
            label="I",
            bindings=("center",),
        )
    )


def build_line_circle(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a line circle figure."""
    assert (
        problem_data.domain == "math.line_circle"
        and problem_data.line_circle_data is not None
    )
    lines, (h, k, radius) = problem_data.line_circle_data
    extent = max(5.5, abs(h) + radius + 0.7, abs(k) + radius + 0.7)
    scale = 220.0 / extent

    def canvas(x: float, y: float) -> tuple[float, float]:
        return (round(400 + scale * x, 2), round(300 - scale * y, 2))

    elements.extend(
        (
            PointElement(id="p_O", x=400, y=300, label="O", bindings=("O",)),
            PolylineElement(id="curve_axis_x", points=((100, 300), (700, 300))),
            PolylineElement(id="curve_axis_y", points=((400, 540), (400, 60))),
        )
    )
    for index, (a, b, c) in enumerate(lines, start=1):
        crossings: list[tuple[float, float]] = []
        if abs(b) > 1e-9:
            for x in (-extent, extent):
                y = -(a * x + c) / b
                if -extent <= y <= extent:
                    crossings.append((x, y))
        if abs(a) > 1e-9:
            for y in (-extent, extent):
                x = -(b * y + c) / a
                if -extent <= x <= extent and all(
                    math.hypot(x - px, y - py) > 1e-7 for px, py in crossings
                ):
                    crossings.append((x, y))
        if len(crossings) != 2:
            continue
        crossings.sort()
        elements.append(
            PolylineElement(
                id=f"line_d{index}",
                points=tuple(canvas(*point) for point in crossings),
            )
        )
        label_x, label_y = canvas(*crossings[-1])
        elements.append(
            LabelElement(
                id=f"lbl_d{index}",
                x=min(780, label_x + 16),
                y=max(15, min(580, label_y - 10)),
                text=f"d{index}",
            )
        )
    if radius > 0:
        circle_points = tuple(
            canvas(
                h + radius * math.cos(2 * math.pi * i / 120),
                k + radius * math.sin(2 * math.pi * i / 120),
            )
            for i in range(121)
        )
        elements.append(PolylineElement(id="curve_circle", points=circle_points))
        label_x, label_y = canvas(h + radius, k)
        elements.append(
            LabelElement(
                id="lbl_circle",
                x=min(780, label_x + 18),
                y=label_y - 14,
                text="C",
            )
        )


def build_conic(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a conic figure."""
    assert problem_data.domain == "math.conic" and problem_data.conic_data is not None
    kind, first, second = problem_data.conic_data
    chord = problem_data.conic_chord
    if chord is not None:
        # Specialized layout for focal chord on parabola
        k = first
        f_x, f_y = chord.focus
        a_x, a_y = chord.point_a
        b_x, b_y = chord.point_b
        m_x, m_y = chord.midpoint

        # Compute bounding box in math units
        y_min = min(a_y, b_y)
        y_max = max(a_y, b_y)
        t_min = y_min - 1.2
        t_max = y_max + 1.2
        x_max = max(a_x, b_x, f_x, (t_min * t_min) / k, (t_max * t_max) / k)

        span_y = max(1.0, t_max - t_min)
        span_x = max(1.0, x_max)

        scale_x = 440.0 / (span_x + 1.5)
        scale_y = 440.0 / span_y
        scale = min(scale_x, scale_y, 40.0)

        x_o = 260.0
        y_o = 80.0 + scale * t_max

        def to_canvas(mx: float, my: float) -> tuple[float, float]:
            return (round(x_o + scale * mx, 2), round(y_o - scale * my, 2))

        cx_o, cy_o = to_canvas(0.0, 0.0)
        cx_f, cy_f = to_canvas(f_x, f_y)
        cx_a, cy_a = to_canvas(a_x, a_y)
        cx_b, cy_b = to_canvas(b_x, b_y)
        cx_m, cy_m = to_canvas(m_x, m_y)

        # 1. Origin and Points
        elements.append(
            PointElement(id="p_O", x=cx_o, y=cy_o, label="O", bindings=("O",))
        )
        elements.append(
            PointElement(
                id=f"p_{chord.focus_label}",
                x=cx_f,
                y=cy_f,
                label=chord.focus_label,
                bindings=(chord.focus_label,),
            )
        )
        elements.append(
            PointElement(
                id=f"p_{chord.point_a_label}",
                x=cx_a,
                y=cy_a,
                label=chord.point_a_label,
                bindings=(chord.point_a_label,),
            )
        )
        elements.append(
            PointElement(
                id=f"p_{chord.point_b_label}",
                x=cx_b,
                y=cy_b,
                label=chord.point_b_label,
                bindings=(chord.point_b_label,),
            )
        )
        elements.append(
            PointElement(
                id=f"p_{chord.midpoint_label}",
                x=cx_m,
                y=cy_m,
                label=chord.midpoint_label,
                bindings=(chord.midpoint_label,),
            )
        )

        # 2. Segment AB
        seg_id = f"{chord.point_a_label}{chord.point_b_label}"
        elements.append(
            SegmentElement(
                id=f"s_{seg_id}",
                from_point=f"p_{chord.point_a_label}",
                to_point=f"p_{chord.point_b_label}",
                bindings=(seg_id,),
            )
        )

        # 3. Line d extension and label "d"
        dx = cx_a - cx_b
        dy = cy_a - cy_b
        d_len = math.hypot(dx, dy)
        if d_len > 1e-4:
            ux, uy = dx / d_len, dy / d_len
            ext_top = (
                round(cx_a + 25.0 * ux, 2),
                round(cy_a + 25.0 * uy, 2),
            )
            ext_bot = (
                round(cx_b - 25.0 * ux, 2),
                round(cy_b - 25.0 * uy, 2),
            )
            elements.append(
                PolylineElement(id="line_d_top", points=(ext_top, (cx_a, cy_a)))
            )
            elements.append(
                PolylineElement(id="line_d_bot", points=((cx_b, cy_b), ext_bot))
            )
            lbl_d_x = max(10.0, min(790.0, ext_top[0] - 12.0))
            lbl_d_y = max(15.0, min(585.0, ext_top[1] - 10.0))
            elements.append(
                LabelElement(
                    id="lbl_line_d",
                    x=lbl_d_x,
                    y=lbl_d_y,
                    text=chord.line_label,
                )
            )

        # 4. Projection dashed line for midpoint M
        if chord.projection_axis == "y":
            proj_pt = (cx_o, cy_m)
            elements.append(
                PolylineElement(
                    id="proj_M",
                    points=(proj_pt, (cx_m, cy_m)),
                    style="dashed",
                )
            )
            lbl_val_x = max(10.0, cx_o - 18.0)
            elements.append(
                LabelElement(
                    id="lbl_val_y",
                    x=lbl_val_x,
                    y=cy_m,
                    text=chord.projection_label,
                )
            )
        else:
            proj_pt = (cx_m, cy_o)
            elements.append(
                PolylineElement(
                    id="proj_M",
                    points=((cx_m, cy_m), proj_pt),
                    style="dashed",
                )
            )
            lbl_val_y = min(585.0, cy_o + 16.0)
            elements.append(
                LabelElement(
                    id="lbl_val_x",
                    x=cx_m,
                    y=lbl_val_y,
                    text=chord.projection_label,
                )
            )

        # 5. Axes Ox and Oy with labels
        axis_x_start = max(10.0, cx_o - 140.0)
        axis_x_end = min(780.0, cx_o + scale * (x_max + 1.2))
        axis_y_bottom = min(580.0, cy_o + scale * abs(t_min) + 30.0)
        axis_y_top = max(20.0, cy_o - scale * t_max - 30.0)

        elements.append(
            PolylineElement(
                id="curve_axis_x",
                points=((axis_x_start, cy_o), (axis_x_end, cy_o)),
            )
        )
        elements.append(
            PolylineElement(
                id="curve_axis_y",
                points=((cx_o, axis_y_bottom), (cx_o, axis_y_top)),
            )
        )
        elements.append(
            LabelElement(
                id="lbl_axis_x",
                x=min(790.0, axis_x_end + 12.0),
                y=cy_o,
                text="x",
            )
        )
        elements.append(
            LabelElement(
                id="lbl_axis_y",
                x=cx_o,
                y=max(12.0, axis_y_top - 12.0),
                text="y",
            )
        )

        # 6. Parabola curve
        coords = []
        for i in range(101):
            t = t_min + (t_max - t_min) * i / 100
            x = (t * t) / k
            coords.append(to_canvas(x, t))
        elements.append(PolylineElement(id="curve_conic", points=tuple(coords)))

    else:
        elements.append(
            PointElement(id="p_O", x=400, y=300, label="O", bindings=("O",))
        )
        elements.append(
            PolylineElement(id="curve_axis_x", points=((100, 300), (700, 300)))
        )
        elements.append(
            PolylineElement(id="curve_axis_y", points=((400, 540), (400, 60)))
        )
        if kind == "ellipse":
            a, b = math.sqrt(first), math.sqrt(second)
            scale = min(200 / a, 190 / b, 80)
            conic_curve = tuple(
                (
                    round(400 + scale * a * math.cos(2 * math.pi * i / 80), 2),
                    round(300 - scale * b * math.sin(2 * math.pi * i / 80), 2),
                )
                for i in range(81)
            )
            elements.append(PolylineElement(id="curve_conic", points=conic_curve))
        elif kind == "hyperbola":
            a, b = math.sqrt(first), math.sqrt(second)
            scale = min(210 / (a * math.cosh(1.4)), 190 / (b * math.sinh(1.4)), 80)
            for side in (-1, 1):
                conic_curve = tuple(
                    (
                        round(
                            400 + side * scale * a * math.cosh(-1.4 + 2.8 * i / 60),
                            2,
                        ),
                        round(
                            300 - scale * b * math.sinh(-1.4 + 2.8 * i / 60),
                            2,
                        ),
                    )
                    for i in range(61)
                )
                elements.append(
                    PolylineElement(id=f"curve_branch_{side + 1}", points=conic_curve)
                )
        else:
            k = first
            transverse = min(5.0, max(0.5, math.sqrt(abs(k) * 5)))
            longitudinal = transverse * transverse / abs(k)
            scale = min(200 / longitudinal, 190 / transverse, 80)
            coords = []
            for i in range(81):
                t = -transverse + 2 * transverse * i / 80
                x, y = (t * t / k, t) if kind == "sideways_parabola" else (t, t * t / k)
                coords.append((round(400 + scale * x, 2), round(300 - scale * y, 2)))
            elements.append(PolylineElement(id="curve_conic", points=tuple(coords)))
