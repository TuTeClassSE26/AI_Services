"""Function graphs: polynomial, extended (trig, exp, log) and piecewise."""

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
from app.services.stem_visual.spec_builders.quadratic import (
    _quadratic_graph_view,
)


def build_piecewise_graph(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a piecewise graph figure."""
    assert (
        problem_data.domain == "math.piecewise_graph"
        and problem_data.piecewise_data is not None
    )
    from app.services.stem_visual.templates.extended_graph import (
        evaluate_graph_expression,
    )

    left, right, cut, left_inclusive = problem_data.piecewise_data
    lo, hi = min(-5.0, cut - 5), max(5.0, cut + 5)
    xscale = 580 / (hi - lo)
    samples = []
    for expr, start, stop in ((left, lo, cut), (right, cut, hi)):
        branch = [
            (
                start + (stop - start) * i / 120,
                evaluate_graph_expression(expr, start + (stop - start) * i / 120),
            )
            for i in range(121)
        ]
        samples.append(branch)
    visible = [
        abs(y)
        for branch in samples
        for _, y in branch
        if y is not None and abs(y) < 1000
    ]
    cap = max(2.0, sorted(visible)[int(0.85 * (len(visible) - 1))]) if visible else 2.0
    yscale = min(75.0, 210 / cap)

    def map_point(x, y):
        return (
            round(110 + (x - lo) * xscale, 2),
            round(300 - y * yscale, 2),
        )

    xzero = 110 + (0 - lo) * xscale
    elements.append(PointElement(id="p_O", x=xzero, y=300, label="O", bindings=("O",)))
    elements.append(PolylineElement(id="curve_axis_x", points=((100, 300), (700, 300))))
    if 100 <= xzero <= 700:
        elements.append(
            PolylineElement(id="curve_axis_y", points=((xzero, 520), (xzero, 80)))
        )
    for side, branch in enumerate(samples):
        current: list[tuple[float, float]] = []
        for x, y in branch:
            if y is None or abs(y * yscale) > 210:
                if len(current) >= 2:
                    elements.append(
                        PolylineElement(
                            id=f"curve_piece_{side}_{len(elements)}",
                            points=tuple(current),
                        )
                    )
                current = []
            else:
                current.append(map_point(x, y))
        if len(current) >= 2:
            elements.append(
                PolylineElement(
                    id=f"curve_piece_{side}_{len(elements)}",
                    points=tuple(current),
                )
            )
        endpoint = branch[-1 if side == 0 else 0][1]
        if endpoint is not None and abs(endpoint * yscale) <= 210:
            px, py = map_point(cut, endpoint)
            closed = left_inclusive if side == 0 else not left_inclusive
            if closed:
                elements.append(
                    PointElement(
                        id=f"p_endpoint_{side}",
                        x=px,
                        y=py,
                        bindings=(f"endpoint_{side}",),
                    )
                )
            else:
                circle = tuple(
                    (
                        round(px + 5 * math.cos(i * 2 * math.pi / 24), 2),
                        round(py + 5 * math.sin(i * 2 * math.pi / 24), 2),
                    )
                    for i in range(25)
                )
                elements.append(PolylineElement(id=f"curve_open_{side}", points=circle))


def build_rational_graph(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Graph of a rational function with its asymptotes."""
    assert (
        problem_data.domain == "math.extended_graph"
        and problem_data.graph_rational_coefficients is not None
    )
    a, b, c, d = problem_data.graph_rational_coefficients
    vertical = -d / c
    horizontal = a / c
    x_intercept = -b / a if abs(a) > 1e-9 else None
    y_intercept = b / d if abs(d) > 1e-9 else None
    x_extent = max(
        5.0,
        abs(vertical) + 2,
        abs(x_intercept) + 2 if x_intercept is not None else 0,
    )
    y_extent = max(
        4.0,
        abs(horizontal) + 1.5,
        abs(y_intercept) + 1.5 if y_intercept is not None else 0,
    )
    sx = min(52.0, 280.0 / x_extent)
    sy = min(55.0, 205.0 / y_extent)

    def rational_canvas(x: float, y: float) -> tuple[float, float]:
        return round(400 + sx * x, 2), round(300 - sy * y, 2)

    elements.extend(
        (
            PointElement(id="p_O", x=400, y=300, label="O", bindings=("O",)),
            PolylineElement(id="curve_axis_x", points=((100, 300), (700, 300))),
            PolylineElement(id="curve_axis_y", points=((400, 535), (400, 65))),
            PolylineElement(
                id="curve_asymptote_vertical",
                style="dashed",
                points=(
                    (rational_canvas(vertical, 0)[0], 65),
                    (rational_canvas(vertical, 0)[0], 535),
                ),
            ),
            PolylineElement(
                id="curve_asymptote_horizontal",
                style="dashed",
                points=(
                    (100, rational_canvas(0, horizontal)[1]),
                    (700, rational_canvas(0, horizontal)[1]),
                ),
            ),
        )
    )
    branches: list[list[tuple[float, float]]] = []
    branch: list[tuple[float, float]] = []
    for index in range(201):
        x = -300 / sx + 600 * index / (200 * sx)
        denominator = c * x + d
        y = (a * x + b) / denominator if abs(denominator) > 1e-8 else None
        if (
            y is None
            or abs(sy * y) > 210
            or (branch and abs(branch[-1][1] - rational_canvas(x, y)[1]) > 70)
        ):
            if len(branch) >= 2:
                branches.append(branch)
            branch = []
        if y is not None and abs(sy * y) <= 210:
            branch.append(rational_canvas(x, y))
    if len(branch) >= 2:
        branches.append(branch)
    for index, coords in enumerate(branches):
        elements.append(
            PolylineElement(id=f"curve_graph_{index}", points=tuple(coords))
        )
    if x_intercept is not None and abs(c * x_intercept + d) > 1e-8:
        px, py = rational_canvas(x_intercept, 0)
        elements.append(PointElement(id="p_x_intercept", x=px, y=py, label="M"))
    if y_intercept is not None:
        px, py = rational_canvas(0, y_intercept)
        elements.append(PointElement(id="p_y_intercept", x=px, y=py, label="N"))
    elements.append(LabelElement(id="lbl_rational", x=660, y=160, text="C"))


def build_sine_wave_graph(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Graph of the sine wave given on an interval."""
    assert (
        problem_data.domain == "math.extended_graph"
        and problem_data.graph_expression is not None
        and (problem_data.graph_domain_interval is not None)
    )
    low, high = problem_data.graph_domain_interval

    def graph_x(value: float) -> float:
        return round(100 + 600 * (value - low) / (high - low), 2)

    elements.extend(
        (
            PointElement(id="p_O", x=graph_x(0), y=380, label="O", bindings=("O",)),
            PolylineElement(id="curve_axis_x", points=((75, 380), (730, 380))),
            PolylineElement(
                id="curve_axis_y",
                points=((graph_x(0), 70), (graph_x(0), 530)),
            ),
            LabelElement(id="lbl_formula", x=105, y=45, text="f(x)=2sin(2x-π/3)+1"),
            LabelElement(id="lbl_left_bound", x=100, y=405, text="-π/2"),
            LabelElement(id="lbl_right_bound", x=700, y=405, text="3π/2"),
        )
    )


def build_extended_graph(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a extended graph figure."""
    assert (
        problem_data.domain == "math.extended_graph"
        and problem_data.graph_expression is not None
    )
    from app.services.stem_visual.templates.extended_graph import (
        evaluate_graph_expression,
    )

    expression = problem_data.graph_expression
    x_min, x_max = (
        problem_data.graph_domain_interval
        if problem_data.graph_domain_interval is not None
        else (-5.0, 5.0)
    )
    if (
        problem_data.graph_variation_requested or problem_data.graph_tangent_at_critical
    ) and problem_data.graph_domain_interval is None:
        from app.services.stem_visual.templates.graph_features import (
            polynomial_features,
        )

        local_critical, _ = polynomial_features(expression)
        if local_critical:
            critical_x = [point[0] for point in local_critical]
            margin = max(1.5, (max(critical_x) - min(critical_x)) * 0.75)
            x_min, x_max = (
                min(critical_x) - margin,
                max(critical_x) + margin,
            )
            x_min, x_max = min(x_min, -0.5), max(x_max, 0.5)
    scale_x = min(52.0, 280.0 / max(abs(x_min), abs(x_max), 1.0))
    sampled = [
        (
            x_min + (x_max - x_min) * i / 240,
            evaluate_graph_expression(expression, x_min + (x_max - x_min) * i / 240),
        )
        for i in range(241)
    ]
    magnitudes = sorted(abs(y) for _, y in sampled if y is not None)
    cap = max(2.0, magnitudes[int(0.85 * (len(magnitudes) - 1))]) if magnitudes else 2.0
    scale_y = min(80.0, 205.0 / cap)
    extra_y: list[float] = []
    if problem_data.graph_secant_points is not None:
        extra_y.extend(abs(pt[1]) for pt in problem_data.graph_secant_points)
    if extra_y:
        scale_y = min(scale_y, 200.0 / max(1.0, *extra_y))
    if problem_data.graph_domain_interval is not None:
        from app.services.stem_visual.templates.extended_graph import (
            evaluate_graph_expression,
        )

        endpoint_values = [
            evaluate_graph_expression(expression, value) for value in (x_min, x_max)
        ]
        finite_endpoints = [
            abs(value) for value in endpoint_values if value is not None
        ]
        if finite_endpoints:
            scale_y = min(scale_y, 200.0 / max(1.0, *finite_endpoints))
    elements.append(PointElement(id="p_O", x=400, y=300, label="O", bindings=("O",)))
    elements.append(PolylineElement(id="curve_axis_x", points=((100, 300), (700, 300))))
    elements.append(PolylineElement(id="curve_axis_y", points=((400, 535), (400, 65))))
    branches: list[list[tuple[float, float]]] = []
    current: list[tuple[float, float]] = []
    previous_y: float | None = None
    for x, y in sampled:
        if (
            y is None
            or abs(y * scale_y) > 215
            or (previous_y is not None and abs((y - previous_y) * scale_y) > 105)
        ):
            if len(current) >= 2:
                branches.append(current)
            current = []
        if y is not None and abs(y * scale_y) <= 215:
            current.append((round(400 + scale_x * x, 2), round(300 - scale_y * y, 2)))
        previous_y = y
    if len(current) >= 2:
        branches.append(current)
    for index, branch in enumerate(branches):
        elements.append(
            PolylineElement(
                id=f"curve_graph_{index}",
                points=tuple(branch),
                bindings=(f"graph_{index}",),
            )
        )

    from app.services.stem_visual.templates.graph_features import (
        polynomial_features,
        rational_features,
    )

    critical, intersections = polynomial_features(
        expression,
        problem_data.graph_domain_interval,
        problem_data.graph_second_expression,
    )
    if not intersections and problem_data.graph_second_expression is not None:
        sec_expr = problem_data.graph_second_expression
        n_steps = 600
        p_x = x_min
        v1 = evaluate_graph_expression(expression, p_x)
        v2 = evaluate_graph_expression(sec_expr, p_x)
        p_d = (v1 - v2) if v1 is not None and v2 is not None else 0.0
        cand_intersections: list[tuple[float, float]] = []
        if abs(p_d) < 1e-6 and v1 is not None:
            cand_intersections.append((round(p_x, 4), round(v1, 4)))
        for step_idx in range(1, n_steps + 1):
            cur_x = x_min + (x_max - x_min) * step_idx / n_steps
            f_c = evaluate_graph_expression(expression, cur_x)
            s_c = evaluate_graph_expression(sec_expr, cur_x)
            if f_c is None or s_c is None:
                continue
            cur_d = f_c - s_c
            if abs(cur_d) < 1e-6:
                cand_intersections.append((round(cur_x, 4), round(f_c, 4)))
            elif p_d * cur_d < 0:
                ra, rb = p_x, cur_x
                for _ in range(25):
                    r_mid = (ra + rb) / 2
                    fm = evaluate_graph_expression(expression, r_mid)
                    sm = evaluate_graph_expression(sec_expr, r_mid)
                    if fm is None or sm is None:
                        break
                    d_m = fm - sm
                    if p_d * d_m <= 0:
                        rb = r_mid
                    else:
                        ra = r_mid
                        p_d = d_m
                r_root = (ra + rb) / 2
                r_y = evaluate_graph_expression(expression, r_root)
                if r_y is not None:
                    cand_intersections.append((round(r_root, 4), round(r_y, 4)))
            p_x, p_d = cur_x, cur_d
        dedup: list[tuple[float, float]] = []
        for pt in cand_intersections:
            if not any(abs(pt[0] - d[0]) < 1e-3 for d in dedup):
                dedup.append(pt)
        intersections = tuple(dedup)
    holes, poles, linear_asymptote = rational_features(expression)
    if problem_data.graph_variation_requested and critical:
        # Reserve the lower third of the viewport for a real table.
        transformed: list[TypedSpecElement] = []
        for item in elements:
            if isinstance(item, PointElement):
                transformed.append(
                    item.model_copy(update={"y": round(10 + 0.6 * item.y, 2)})
                )
            elif isinstance(item, PolylineElement):
                transformed.append(
                    item.model_copy(
                        update={
                            "points": tuple(
                                (px, round(10 + 0.6 * py, 2)) for px, py in item.points
                            )
                        }
                    )
                )
            elif isinstance(item, LabelElement):
                transformed.append(
                    item.model_copy(update={"y": round(10 + 0.6 * item.y, 2)})
                )
            else:
                transformed.append(item)
        elements[:] = transformed

        def table_line(
            name: str, a: tuple[float, float], b: tuple[float, float]
        ) -> None:
            elements.append(PolylineElement(id=f"curve_table_{name}", points=(a, b)))

        for name, y in (
            ("top", 365.0),
            ("row_x", 415.0),
            ("row_prime", 465.0),
            ("bottom", 575.0),
        ):
            table_line(name, (100.0, y), (700.0, y))
        for name, x_rule in (
            ("left", 100.0),
            ("header", 190.0),
            ("right", 700.0),
        ):
            table_line(name, (x_rule, 365.0), (x_rule, 575.0))
        for name, y, value in (
            ("x", 390.0, "x"),
            ("prime", 440.0, "f'(x)"),
            ("value", 525.0, "f(x)"),
        ):
            elements.append(
                LabelElement(id=f"lbl_table_header_{name}", x=145.0, y=y, text=value)
            )

        xs = [
            190.0 + 510.0 * (index + 1) / (len(critical) + 1)
            for index in range(len(critical))
        ]

        def fmt(value: float) -> str:
            return (
                str(int(round(value)))
                if abs(value - round(value)) < 1e-7
                else f"{value:.2f}".rstrip("0").rstrip(".")
            )

        for index, ((root, crit_val), px) in enumerate(zip(critical, xs, strict=True)):
            table_line(f"critical_{index}", (px, 365.0), (px, 575.0))
            elements.append(
                LabelElement(id=f"lbl_table_x_{index}", x=px, y=390.0, text=fmt(root))
            )
            elements.append(
                LabelElement(id=f"lbl_table_zero_{index}", x=px, y=440.0, text="0")
            )
            left_probe = root - 0.05
            right_probe = root + 0.05
            from app.services.stem_visual.templates.extended_graph import (
                evaluate_graph_expression,
            )

            left_value = evaluate_graph_expression(expression, left_probe)
            center_value = evaluate_graph_expression(expression, root)
            right_value = evaluate_graph_expression(expression, right_probe)
            is_max = (
                left_value is not None
                and center_value is not None
                and right_value is not None
                and center_value > left_value
                and center_value > right_value
            )
            elements.append(
                LabelElement(
                    id=f"lbl_table_extremum_{index}",
                    x=px,
                    y=495.0 if is_max else 553.0,
                    text=fmt(crit_val),
                )
            )

        separators = [190.0, *xs, 700.0]
        root_values = [root for root, _ in critical]
        probes = [
            root_values[0] - 1.0,
            *((a + b) / 2 for a, b in zip(root_values, root_values[1:], strict=False)),
            root_values[-1] + 1.0,
        ]
        directions: list[bool] = []
        for index, probe in enumerate(probes):
            before = evaluate_graph_expression(expression, probe - 0.001)
            after = evaluate_graph_expression(expression, probe + 0.001)
            increasing = bool(
                before is not None and after is not None and after > before
            )
            directions.append(increasing)
            middle_x = (separators[index] + separators[index + 1]) / 2
            elements.append(
                LabelElement(
                    id=f"lbl_table_sign_{index}",
                    x=middle_x,
                    y=440.0,
                    text="+" if increasing else "−",
                )
            )
            x_start, x_end = (
                separators[index] + 22.0,
                separators[index + 1] - 22.0,
            )
            y_start, y_end = (550.0, 495.0) if increasing else (495.0, 550.0)
            for suffix, px, py in (
                ("start", x_start, y_start),
                ("end", x_end, y_end),
            ):
                elements.append(
                    PointElement(
                        id=f"p_table_arrow_{index}_{suffix}",
                        x=px,
                        y=py,
                        visible=False,
                    )
                )
            elements.append(
                SegmentElement(
                    id=f"s_table_arrow_{index}",
                    from_point=f"p_table_arrow_{index}_start",
                    to_point=f"p_table_arrow_{index}_end",
                    arrow_end=True,
                )
            )
        for side, probe, px in (
            ("left", -10.0, 220.0),
            ("right", 10.0, 680.0),
        ):
            far = evaluate_graph_expression(expression, probe)
            if far is not None:
                elements.append(
                    LabelElement(
                        id=f"lbl_table_{side}_inf",
                        x=px,
                        y=563.0 if far < 0 else 480.0,
                        text="−∞" if far < 0 else "+∞",
                    )
                )
        elements.extend(
            (
                LabelElement(id="lbl_table_x_minus_inf", x=215.0, y=390.0, text="−∞"),
                LabelElement(id="lbl_table_x_plus_inf", x=675.0, y=390.0, text="+∞"),
            )
        )

    graph_origin_y = (
        190.0 if problem_data.graph_variation_requested and critical else 300.0
    )
    graph_y_scale = scale_y * (
        0.6 if problem_data.graph_variation_requested and critical else 1.0
    )
    for index, (x_value, y_value) in enumerate(holes):
        if x_min <= x_value <= x_max and abs(y_value * graph_y_scale) <= 205:
            hx = 400 + scale_x * x_value
            hy = graph_origin_y - graph_y_scale * y_value
            ring = tuple(
                (
                    round(hx + 6 * math.cos(2 * math.pi * step / 24), 2),
                    round(hy + 6 * math.sin(2 * math.pi * step / 24), 2),
                )
                for step in range(25)
            )
            elements.append(PolylineElement(id=f"curve_hole_{index}", points=ring))
    for index, pole in enumerate(poles):
        if x_min <= pole <= x_max:
            px = round(400 + scale_x * pole, 2)
            elements.append(
                PolylineElement(
                    id=f"curve_asymptote_vertical_{index}",
                    points=((px, 65.0), (px, 535.0)),
                    style="dashed",
                )
            )
    if linear_asymptote is not None:
        slope, intercept = linear_asymptote
        bound = 200.0 / graph_y_scale
        line_low, line_high = x_min, x_max
        if abs(slope) > 1e-9:
            clip_a, clip_b = sorted(
                ((-bound - intercept) / slope, (bound - intercept) / slope)
            )
            line_low, line_high = max(line_low, clip_a), min(line_high, clip_b)
        if line_low < line_high:
            elements.append(
                PolylineElement(
                    id="curve_asymptote_linear",
                    style="dashed",
                    points=(
                        (
                            round(400 + scale_x * line_low, 2),
                            round(
                                graph_origin_y
                                - graph_y_scale * (slope * line_low + intercept),
                                2,
                            ),
                        ),
                        (
                            round(400 + scale_x * line_high, 2),
                            round(
                                graph_origin_y
                                - graph_y_scale * (slope * line_high + intercept),
                                2,
                            ),
                        ),
                    ),
                )
            )
    for index, (x_value, y_value) in enumerate(critical):
        if x_min <= x_value <= x_max:
            elements.append(
                PointElement(
                    id=f"p_graph_critical_{index}",
                    x=round(400 + scale_x * x_value, 2),
                    y=round(graph_origin_y - graph_y_scale * y_value, 2),
                )
            )
    for index, (x_value, y_value) in enumerate(problem_data.graph_marked_points):
        if x_min <= x_value <= x_max and abs(y_value * graph_y_scale) <= 205:
            elements.append(
                PointElement(
                    id=f"p_graph_marked_{index}",
                    x=round(400 + scale_x * x_value, 2),
                    y=round(graph_origin_y - graph_y_scale * y_value, 2),
                    bindings=(f"marked_{index}",),
                )
            )
    if problem_data.graph_domain_interval is not None:
        for ep_name, ep_x in (("left", x_min), ("right", x_max)):
            ep_y = evaluate_graph_expression(expression, ep_x)
            if ep_y is not None and abs(ep_y * graph_y_scale) <= 205:
                elements.append(
                    PointElement(
                        id=f"p_graph_endpoint_{ep_name}",
                        x=round(400 + scale_x * ep_x, 2),
                        y=round(graph_origin_y - graph_y_scale * ep_y, 2),
                    )
                )
    if problem_data.graph_second_expression is not None:
        second_expression = problem_data.graph_second_expression
        second_branches: list[list[tuple[float, float]]] = []
        second_current: list[tuple[float, float]] = []
        sec_previous_y: float | None = None
        for index in range(241):
            sample_x = x_min + (x_max - x_min) * index / 240
            sample_y = evaluate_graph_expression(second_expression, sample_x)
            if (
                sample_y is None
                or abs(sample_y * graph_y_scale)
                > (135 if problem_data.graph_variation_requested and critical else 200)
                or (
                    sec_previous_y is not None
                    and sample_y is not None
                    and abs((sample_y - sec_previous_y) * graph_y_scale) > 105
                )
            ):
                if len(second_current) >= 2:
                    second_branches.append(second_current)
                second_current = []
            if sample_y is not None and abs(sample_y * graph_y_scale) <= (
                135 if problem_data.graph_variation_requested and critical else 200
            ):
                second_current.append(
                    (
                        round(400 + scale_x * sample_x, 2),
                        round(graph_origin_y - graph_y_scale * sample_y, 2),
                    )
                )
            sec_previous_y = sample_y
        if len(second_current) >= 2:
            second_branches.append(second_current)
        for index, branch in enumerate(second_branches):
            elements.append(
                PolylineElement(id=f"curve_second_graph_{index}", points=tuple(branch))
            )
    for family_index, family_expression in enumerate(
        problem_data.graph_family_expressions
    ):
        family_current: list[tuple[float, float]] = []
        family_branches: list[list[tuple[float, float]]] = []
        for step in range(241):
            sample_x = x_min + (x_max - x_min) * step / 240
            sample_y = evaluate_graph_expression(family_expression, sample_x)
            if sample_y is None or abs(sample_y * graph_y_scale) > 200:
                if len(family_current) >= 2:
                    family_branches.append(family_current)
                family_current = []
            else:
                family_current.append(
                    (
                        round(400 + scale_x * sample_x, 2),
                        round(graph_origin_y - graph_y_scale * sample_y, 2),
                    )
                )
        if len(family_current) >= 2:
            family_branches.append(family_current)
        for branch_index, branch in enumerate(family_branches):
            elements.append(
                PolylineElement(
                    id=f"curve_family_{family_index}_{branch_index}",
                    points=tuple(branch),
                )
            )
    if (
        problem_data.graph_tangent_x
        or problem_data.graph_tangent_at_critical
        or problem_data.graph_tangent_at_inflection
        or problem_data.graph_secant_points is not None
    ):
        from app.services.stem_visual.templates.graph_features import (
            polynomial_derivative_features,
        )

        def add_affine_line(
            name: str, x0: float, y0: float, slope: float | None
        ) -> None:
            if slope is None:
                px = round(400 + scale_x * x0, 2)
                if 70 <= px <= 730:
                    elements.append(
                        PolylineElement(id=name, points=((px, 65.0), (px, 535.0)))
                    )
                return
            low, high = x_min, x_max
            bound = 200.0 / graph_y_scale
            if abs(slope) > 1e-9:
                clip_a, clip_b = sorted(
                    (x0 + (-bound - y0) / slope, x0 + (bound - y0) / slope)
                )
                low, high = max(low, clip_a), min(high, clip_b)
            if low < high:
                elements.append(
                    PolylineElement(
                        id=name,
                        points=(
                            (
                                round(400 + scale_x * low, 2),
                                round(
                                    graph_origin_y
                                    - graph_y_scale * (y0 + slope * (low - x0)),
                                    2,
                                ),
                            ),
                            (
                                round(400 + scale_x * high, 2),
                                round(
                                    graph_origin_y
                                    - graph_y_scale * (y0 + slope * (high - x0)),
                                    2,
                                ),
                            ),
                        ),
                    )
                )

        tangent_abscissas = list(problem_data.graph_tangent_x)
        if problem_data.graph_tangent_at_critical:
            tangent_abscissas.extend(x_value for x_value, _ in critical)
        if problem_data.graph_tangent_at_inflection:
            _, inflection_x = polynomial_derivative_features(expression)
            tangent_abscissas.extend(inflection_x)
        for index, at_x in enumerate(tangent_abscissas):
            at_y = evaluate_graph_expression(expression, at_x)
            tangent_slope, _ = polynomial_derivative_features(expression, at_x)
            if at_y is None or tangent_slope is None:
                continue
            add_affine_line(f"curve_tangent_{index}", at_x, at_y, tangent_slope)
            elements.append(
                PointElement(
                    id=f"p_tangent_contact_{index}",
                    x=round(400 + scale_x * at_x, 2),
                    y=round(graph_origin_y - graph_y_scale * at_y, 2),
                )
            )
            if problem_data.graph_normal_requested:
                normal_slope = (
                    None if abs(tangent_slope) < 1e-9 else -1.0 / tangent_slope
                )
                add_affine_line(f"curve_normal_{index}", at_x, at_y, normal_slope)
        if problem_data.graph_secant_points is not None:
            (ax, ay), (bx, by) = problem_data.graph_secant_points
            eval_a = evaluate_graph_expression(expression, ax)
            eval_b = evaluate_graph_expression(expression, bx)
            if (
                eval_a is not None
                and eval_b is not None
                and abs(eval_a - ay) < 1e-7
                and abs(eval_b - by) < 1e-7
            ):
                secant_slope = (by - ay) / (bx - ax) if abs(bx - ax) > 1e-9 else None
                add_affine_line("curve_secant", ax, ay, secant_slope)
                for name, px, py in (("A", ax, ay), ("B", bx, by)):
                    elements.append(
                        PointElement(
                            id=f"p_secant_{name}",
                            x=round(400 + scale_x * px, 2),
                            y=round(graph_origin_y - graph_y_scale * py, 2),
                            label=name,
                        )
                    )
    for index, (x_value, y_value) in enumerate(intersections):
        elements.append(
            PointElement(
                id=f"p_graph_intersection_{index}",
                x=round(400 + scale_x * x_value, 2),
                y=round(graph_origin_y - graph_y_scale * y_value, 2),
            )
        )
    if problem_data.graph_shade_requested:
        shade_interval = problem_data.graph_domain_interval
        if problem_data.graph_second_expression is not None and len(intersections) >= 2:
            shade_interval = (intersections[0][0], intersections[-1][0])
        if shade_interval is not None and shade_interval[0] < shade_interval[1]:
            start, stop = shade_interval
            for index in range(1, 25):
                sample_x = start + (stop - start) * index / 25
                top_y = evaluate_graph_expression(expression, sample_x)
                bottom_y = (
                    evaluate_graph_expression(
                        problem_data.graph_second_expression, sample_x
                    )
                    if problem_data.graph_second_expression is not None
                    else 0.0
                )
                if top_y is None or bottom_y is None:
                    continue
                if max(abs(top_y), abs(bottom_y)) * graph_y_scale > 200:
                    continue
                px = round(400 + scale_x * sample_x, 2)
                elements.append(
                    PolylineElement(
                        id=f"curve_shade_{'positive' if top_y >= bottom_y else 'negative'}_{index}",
                        points=(
                            (
                                px,
                                round(
                                    graph_origin_y - graph_y_scale * top_y,
                                    2,
                                ),
                            ),
                            (
                                px,
                                round(
                                    graph_origin_y - graph_y_scale * bottom_y,
                                    2,
                                ),
                            ),
                        ),
                        style="dashed" if top_y < bottom_y else "solid",
                    )
                )


def build_quadratic_graph(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Graph of a quadratic function (parabola)."""
    assert (
        problem_data.domain == "math.function_graph"
        and problem_data.graph_function_type == "quadratic"
    )
    a, b, c = problem_data.function_coefficients or (0.0, 0.0, 0.0)
    ox, oy, scale, xlow, xhigh, ylow, yhigh = _quadratic_graph_view(a, b, c)

    def graph_canvas(x: float, y: float) -> tuple[float, float]:
        return (round(ox + scale * x, 2), round(oy - scale * y, 2))

    def clipped_line(
        slope: float, intercept: float
    ) -> tuple[tuple[float, float], tuple[float, float]] | None:
        crossings = [(x, slope * x + intercept) for x in (xlow, xhigh)]
        if abs(slope) > 1e-9:
            crossings += [((y - intercept) / slope, y) for y in (ylow, yhigh)]
        inside = [
            (x, y)
            for x, y in crossings
            if xlow - 1e-8 <= x <= xhigh + 1e-8 and ylow - 1e-8 <= y <= yhigh + 1e-8
        ]
        if len(inside) < 2:
            return None
        return graph_canvas(*inside[0]), graph_canvas(*inside[1])

    elements.extend(
        (
            PointElement(id="p_O", x=ox, y=oy, label="O", bindings=("O",)),
            PointElement(
                id="p_X_min",
                x=graph_canvas(xlow, 0)[0],
                y=oy,
                visible=False,
            ),
            PointElement(
                id="p_X_max",
                x=graph_canvas(xhigh, 0)[0],
                y=oy,
                label="x",
                bindings=("X",),
            ),
            PointElement(
                id="p_Y_min",
                x=ox,
                y=graph_canvas(0, ylow)[1],
                visible=False,
            ),
            PointElement(
                id="p_Y_max",
                x=ox,
                y=graph_canvas(0, yhigh)[1],
                label="y",
                bindings=("Y",),
            ),
            SegmentElement(
                id="s_Ox",
                from_point="p_X_min",
                to_point="p_X_max",
                arrow_end=True,
            ),
            SegmentElement(
                id="s_Oy",
                from_point="p_Y_min",
                to_point="p_Y_max",
                arrow_end=True,
            ),
        )
    )
    vertex_x = -b / (2 * a)
    vertex_y = a * vertex_x**2 + b * vertex_x + c
    vx, vy = graph_canvas(vertex_x, vertex_y)
    elements.append(PointElement(id="p_I", x=vx, y=vy, label="I", bindings=("I",)))
    graph_points = []
    for index in range(181):
        x = xlow + (xhigh - xlow) * index / 180
        y = a * x * x + b * x + c
        if ylow <= y <= yhigh:
            graph_points.append(graph_canvas(x, y))
        elif len(graph_points) >= 2:
            elements.append(
                PolylineElement(
                    id=(
                        "curve_parabola"
                        if not any(e.id == "curve_parabola" for e in elements)
                        else f"curve_parabola_{index}"
                    ),
                    points=tuple(graph_points),
                )
            )
            graph_points = []
    if len(graph_points) >= 2:
        elements.append(
            PolylineElement(
                id=(
                    "curve_parabola"
                    if not any(e.id == "curve_parabola" for e in elements)
                    else "curve_parabola_tail"
                ),
                points=tuple(graph_points),
            )
        )
    label_x = min(xhigh - 0.35, vertex_x + 1.6)
    label_y = min(yhigh - 0.25, a * label_x * label_x + b * label_x + c)
    if not (ylow <= label_y <= yhigh):
        label_y = yhigh - 0.25
    lbl_px, lbl_py = graph_canvas(label_x, label_y)
    elements.append(LabelElement(id="lbl_parabola", x=lbl_px, y=lbl_py, text="P"))

    if problem_data.graph_given_line is not None:
        line_slope, line_intercept = problem_data.graph_given_line
        line = clipped_line(line_slope, line_intercept)
        if line:
            elements.append(PolylineElement(id="curve_given_line", points=line))
            elements.append(
                LabelElement(
                    id="lbl_given_line",
                    x=line[1][0] - 13,
                    y=line[1][1] - 15,
                    text="d",
                )
            )

    given = problem_data.graph_given_point
    if (
        given is not None
        and abs(a * given[0] ** 2 + b * given[0] + c - given[1]) <= 1e-7
    ):
        px, py = graph_canvas(*given)
        elements.append(PointElement(id="p_A", x=px, y=py, label="A", bindings=("A",)))
        if problem_data.graph_tangent_requested:
            slope = 2 * a * given[0] + b
            tangent = clipped_line(slope, given[1] - slope * given[0])
            if tangent:
                elements.append(PolylineElement(id="curve_tangent", points=tangent))
                elements.append(
                    LabelElement(
                        id="lbl_tangent",
                        x=tangent[1][0] - 12,
                        y=tangent[1][1] - 15,
                        text="t",
                    )
                )

    if problem_data.graph_given_line and problem_data.graph_intersections_requested:
        line_slope, line_intercept = problem_data.graph_given_line
        delta = (b - line_slope) ** 2 - 4 * a * (c - line_intercept)
        if delta >= 0:
            roots = sorted(
                {
                    round(
                        (-(b - line_slope) + sign * math.sqrt(delta)) / (2 * a),
                        10,
                    )
                    for sign in (-1, 1)
                }
            )
            for index, x in enumerate(roots, start=1):
                y = line_slope * x + line_intercept
                if xlow <= x <= xhigh and ylow <= y <= yhigh:
                    px, py = graph_canvas(x, y)
                    elements.append(
                        PointElement(
                            id=f"p_intersection_{index}",
                            x=px,
                            y=py,
                            label=f"G{index}",
                        )
                    )


def build_function_graph(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a function graph figure."""
    assert problem_data.domain == "math.function_graph"
    ox, oy = 400.0, 300.0
    # Origin & axis points
    elements.append(PointElement(id="p_O", x=ox, y=oy, label="O", bindings=("O",)))
    elements.append(
        PointElement(id="p_X_min", x=120.0, y=oy, label=None, bindings=("X_min",))
    )
    elements.append(
        PointElement(id="p_X_max", x=680.0, y=oy, label="x", bindings=("X",))
    )
    elements.append(
        PointElement(id="p_Y_min", x=ox, y=520.0, label=None, bindings=("Y_min",))
    )
    elements.append(
        PointElement(id="p_Y_max", x=ox, y=80.0, label="y", bindings=("Y",))
    )

    # Axes segments
    elements.append(
        SegmentElement(
            id="s_Ox",
            from_point="p_X_min",
            to_point="p_X_max",
            bindings=("s_Ox",),
        )
    )
    elements.append(
        SegmentElement(
            id="s_Oy",
            from_point="p_Y_min",
            to_point="p_Y_max",
            bindings=("s_Oy",),
        )
    )

    # Axis arrows
    elements.append(
        PointElement(
            id="p_arr_x1",
            x=668.0,
            y=oy - 6.0,
            label=None,
            bindings=("arr_x1",),
        )
    )
    elements.append(
        PointElement(
            id="p_arr_x2",
            x=668.0,
            y=oy + 6.0,
            label=None,
            bindings=("arr_x2",),
        )
    )
    elements.append(
        SegmentElement(
            id="s_arr_x1",
            from_point="p_arr_x1",
            to_point="p_X_max",
            bindings=("arr_x1",),
        )
    )
    elements.append(
        SegmentElement(
            id="s_arr_x2",
            from_point="p_arr_x2",
            to_point="p_X_max",
            bindings=("arr_x2",),
        )
    )

    elements.append(
        PointElement(
            id="p_arr_y1",
            x=ox - 6.0,
            y=92.0,
            label=None,
            bindings=("arr_y1",),
        )
    )
    elements.append(
        PointElement(
            id="p_arr_y2",
            x=ox + 6.0,
            y=92.0,
            label=None,
            bindings=("arr_y2",),
        )
    )
    elements.append(
        SegmentElement(
            id="s_arr_y1",
            from_point="p_arr_y1",
            to_point="p_Y_max",
            bindings=("arr_y1",),
        )
    )
    elements.append(
        SegmentElement(
            id="s_arr_y2",
            from_point="p_arr_y2",
            to_point="p_Y_max",
            bindings=("arr_y2",),
        )
    )

    # Sample the function parsed from the question, including its real vertex.
    a, b, c = problem_data.function_coefficients or (0.0, 0.0, 0.0)
    linear_graph = problem_data.graph_function_type == "linear"
    vertex_x = -b / (2 * a) if a and not linear_graph else 0.0
    x_min, x_max = min(-3.0, vertex_x - 3.0), max(3.0, vertex_x + 3.0)
    scale_x = 270.0 / max(abs(x_min), abs(x_max), 1.0)
    sample_ys = [
        (a * x + b if linear_graph else a * x * x + b * x + c)
        for x in (x_min, x_max, vertex_x, 0.0)
    ]
    scale_y = 190.0 / max(*(abs(y) for y in sample_ys), 1.0)
    curve_points: list[str] = []
    num_samples = 40
    for i in range(num_samples + 1):
        t = x_min + (x_max - x_min) * i / num_samples
        val_y = a * t + b if linear_graph else a * t * t + b * t + c
        px = round(ox + t * scale_x, 1)
        py = round(oy - val_y * scale_y, 1)
        p_id = f"p_curve_{i}"
        elements.append(
            PointElement(
                id=p_id,
                x=px,
                y=py,
                label=None,
                visible=False,
                bindings=(f"curve_{i}",),
            )
        )
        curve_points.append(p_id)

    for i in range(len(curve_points) - 1):
        elements.append(
            SegmentElement(
                id=f"s_curve_{i}",
                from_point=curve_points[i],
                to_point=curve_points[i + 1],
                bindings=(f"curve_seg_{i}",),
            )
        )

    if a and not linear_graph:
        vertex_y = a * vertex_x * vertex_x + b * vertex_x + c
        elements.append(
            PointElement(
                id="p_I",
                x=round(ox + vertex_x * scale_x, 1),
                y=round(oy - vertex_y * scale_y, 1),
                label="I",
                bindings=("I",),
            )
        )
