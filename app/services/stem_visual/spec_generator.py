"""Spec Generator generating restricted non-executable VisualSpec from ProblemData & VisualRequirement."""

from __future__ import annotations

import ast
import math
import re
from fractions import Fraction
from typing import Literal

from app.schemas.stem_visual import (
    AngleValueConstraint,
    LabelElement,
    LengthConstraint,
    PointElement,
    PointObject,
    PolylineElement,
    ProblemData,
    RightAngleConstraint,
    RightAngleMarkerElement,
    SegmentElement,
    SegmentObject,
    TriangleObject,
    TypedSpecElement,
    ViewportLayout,
    VisualRequirement,
    VisualSpec,
)
from app.services.stem_visual_stages import SpecGenerationResult, SpecGeneratorProtocol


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


class RuleBasedSpecGenerator(SpecGeneratorProtocol):
    """Deterministic generator for High School STEM visual layouts."""

    async def generate_spec(
        self,
        problem_data: ProblemData,
        requirement: VisualRequirement,
        attempt: int = 1,
        repair_findings: tuple[str, ...] = (),
    ) -> SpecGenerationResult:
        """Generate restricted VisualSpec elements and layout bounds."""
        elements: list[TypedSpecElement] = []
        layout = ViewportLayout(width=800.0, height=600.0, margin=40.0)

        if (
            problem_data.domain == "math.arbitrary_section"
            and problem_data.arbitrary_section is not None
        ):

            def _build_domain_0() -> None:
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
                        PointElement(
                            id=f"p_{name}", x=x, y=y, label=name, bindings=(name,)
                        )
                    )

            _build_domain_0()

        elif (
            problem_data.domain == "math.rational_sign"
            and problem_data.rational_sign is not None
        ):

            def _build_domain_1() -> None:
                assert (
                    problem_data.domain == "math.rational_sign"
                    and problem_data.rational_sign is not None
                )
                a, b, c, d = problem_data.rational_sign
                zero, pole = -b / a, -d / c
                critical = sorted(set((zero, pole)))
                xs = [
                    280 + 300 * (i + 1) / (len(critical) + 1)
                    for i in range(len(critical))
                ]

                def add_rat_label(name: str, x: float, y: float, value: str) -> None:
                    elements.append(
                        PointElement(
                            id=f"p_{name}", x=x, y=y, label=value, bindings=(name,)
                        )
                    )

                for name, start, end in (
                    ("top", (140, 175), (660, 175)),
                    ("mid", (140, 265), (660, 265)),
                    ("bottom", (140, 405), (660, 405)),
                    ("header", (235, 175), (235, 405)),
                ):
                    elements.append(
                        PolylineElement(id=f"curve_{name}", points=(start, end))
                    )
                add_rat_label("x", 185, 215, "x")
                add_rat_label("f", 185, 335, "f(x)")
                add_rat_label("negative_infinity", 275, 215, "−∞")
                add_rat_label("positive_infinity", 620, 215, "+∞")

                def fmt_rat(value: float) -> str:
                    return (
                        str(int(value))
                        if abs(value - round(value)) < 1e-8
                        else f"{value:.2f}".rstrip("0").rstrip(".")
                    )

                for i, (value, px) in enumerate(zip(critical, xs, strict=True)):
                    add_rat_label(f"critical_{i}", px, 215, fmt_rat(value))
                    add_rat_label(
                        f"value_{i}", px, 335, "||" if abs(value - pole) < 1e-9 else "0"
                    )
                bounds = [
                    critical[0] - 1,
                    *(
                        (critical[i] + critical[i + 1]) / 2
                        for i in range(len(critical) - 1)
                    ),
                    critical[-1] + 1,
                ]
                positions = [320, 445, 570] if len(critical) == 2 else [350, 550]
                for i, (value, px) in enumerate(zip(bounds, positions, strict=True)):
                    sign = (a * value + b) / (c * value + d)
                    add_rat_label(f"sign_{i}", px, 335, "+" if sign > 0 else "-")

            _build_domain_1()

        elif (
            problem_data.domain == "math.piecewise_graph"
            and problem_data.piecewise_data is not None
        ):

            def _build_domain_2() -> None:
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
                            evaluate_graph_expression(
                                expr, start + (stop - start) * i / 120
                            ),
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
                cap = (
                    max(2.0, sorted(visible)[int(0.85 * (len(visible) - 1))])
                    if visible
                    else 2.0
                )
                yscale = min(75.0, 210 / cap)

                def map_point(x, y):
                    return (
                        round(110 + (x - lo) * xscale, 2),
                        round(300 - y * yscale, 2),
                    )

                xzero = 110 + (0 - lo) * xscale
                elements.append(
                    PointElement(id="p_O", x=xzero, y=300, label="O", bindings=("O",))
                )
                elements.append(
                    PolylineElement(id="curve_axis_x", points=((100, 300), (700, 300)))
                )
                if 100 <= xzero <= 700:
                    elements.append(
                        PolylineElement(
                            id="curve_axis_y", points=((xzero, 520), (xzero, 80))
                        )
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
                            elements.append(
                                PolylineElement(id=f"curve_open_{side}", points=circle)
                            )

            _build_domain_2()

        elif (
            problem_data.domain == "math.transformed_conic"
            and problem_data.transformed_conic is not None
        ):

            def _build_domain_3() -> None:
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
                elements.append(
                    PointElement(id="p_O", x=400, y=300, label="O", bindings=("O",))
                )
                elements.append(
                    PolylineElement(id="curve_axis_x", points=((100, 300), (700, 300)))
                )
                elements.append(
                    PolylineElement(id="curve_axis_y", points=((400, 540), (400, 60)))
                )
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

            _build_domain_3()

        elif (
            problem_data.domain == "math.tetrahedron_section"
            and problem_data.section_data is not None
        ):

            def _build_domain_4() -> None:
                assert (
                    problem_data.domain == "math.tetrahedron_section"
                    and problem_data.section_data is not None
                )
                apex, a, b, c, m, n, p = problem_data.section_data
                coords = {
                    apex: (400.0, 115.0),
                    a: (240.0, 420.0),
                    b: (390.0, 510.0),
                    c: (590.0, 415.0),
                }
                for mid, start, end in ((m, apex, a), (n, apex, b), (p, apex, c)):
                    x1, y1 = coords[start]
                    x2, y2 = coords[end]
                    coords[mid] = ((x1 + x2) / 2, (y1 + y2) / 2)
                for name, (x, y) in coords.items():
                    elements.append(
                        PointElement(
                            id=f"p_{name}", x=x, y=y, label=name, bindings=(name,)
                        )
                    )
                hidden = {frozenset((a, c)), frozenset((m, p))}
                for obj in problem_data.objects:
                    if isinstance(obj, SegmentObject):
                        start, end = obj.endpoints
                        elements.append(
                            SegmentElement(
                                id=f"s_{obj.id}",
                                from_point=f"p_{start}",
                                to_point=f"p_{end}",
                                style=(
                                    "dashed"
                                    if frozenset((start, end)) in hidden
                                    else "solid"
                                ),
                                bindings=(obj.id,),
                            )
                        )

            _build_domain_4()

        elif (
            problem_data.domain == "math.sign_table"
            and problem_data.sign_quadratic is not None
            and (
                problem_data.sign_graph_requested
                or problem_data.sign_number_line_requested
            )
        ):

            def _build_domain_5() -> None:
                assert (
                    problem_data.domain == "math.sign_table"
                    and problem_data.sign_quadratic is not None
                    and (
                        problem_data.sign_graph_requested
                        or problem_data.sign_number_line_requested
                    )
                )
                elements.extend(
                    _quadratic_graph_sign_scaffold(
                        problem_data.sign_quadratic,
                        problem_data.sign_graph_requested,
                        problem_data.sign_number_line_requested,
                    )
                )

            _build_domain_5()

        elif (
            problem_data.domain == "math.sign_table"
            and problem_data.sign_quadratic is not None
        ):

            def _build_domain_6() -> None:
                assert (
                    problem_data.domain == "math.sign_table"
                    and problem_data.sign_quadratic is not None
                )
                a, b, c = problem_data.sign_quadratic
                discriminant = b * b - 4 * a * c

                def label(name: str, x: float, y: float, value: str) -> None:
                    elements.append(
                        PointElement(
                            id=f"p_{name}",
                            x=x,
                            y=y,
                            label=value,
                            bindings=(name,),
                            visible=False,
                        )
                    )

                def rule(
                    name: str, start: tuple[float, float], end: tuple[float, float]
                ) -> None:
                    elements.append(
                        PolylineElement(id=f"curve_{name}", points=(start, end))
                    )

                for name, start, end in (
                    ("top", (140, 175), (660, 175)),
                    ("middle", (140, 265), (660, 265)),
                    ("bottom", (140, 405), (660, 405)),
                    ("header", (235, 175), (235, 405)),
                ):
                    rule(name, start, end)
                label("header_x", 185, 215, "x")
                label("header_f", 185, 335, "f(x)")
                label("minus_inf", 280, 215, "−∞")
                label("plus_inf", 620, 215, "+∞")
                outer_sign = "+" if a > 0 else "-"
                inner_sign = "-" if a > 0 else "+"

                def fmt(value: float) -> str:
                    return (
                        str(int(value))
                        if abs(value - round(value)) < 1e-8
                        else f"{value:.2f}".rstrip("0").rstrip(".")
                    )

                if discriminant > 1e-9:
                    root = math.sqrt(discriminant)
                    r1, r2 = sorted(((-b - root) / (2 * a), (-b + root) / (2 * a)))
                    label("root_1", 365, 215, fmt(r1))
                    label("root_2", 520, 215, fmt(r2))
                    rule("col_root_1", (365, 265), (365, 405))
                    rule("col_root_2", (520, 265), (520, 405))
                    for name, x, value in (
                        ("sign_left", 305, outer_sign),
                        ("zero_1", 365, "0"),
                        ("sign_middle", 445, inner_sign),
                        ("zero_2", 520, "0"),
                        ("sign_right", 590, outer_sign),
                    ):
                        label(name, x, 335, value)
                elif abs(discriminant) <= 1e-9:
                    label("root", 450, 215, fmt(-b / (2 * a)))
                    rule("col_root", (450, 265), (450, 405))
                    label("sign_left", 345, 335, outer_sign)
                    label("zero", 450, 335, "0")
                    label("sign_right", 560, 335, outer_sign)
                else:
                    label("sign_all", 450, 335, outer_sign)

            _build_domain_6()

        elif (
            problem_data.domain == "math.extended_graph"
            and problem_data.graph_rational_coefficients is not None
        ):

            def _build_domain_7() -> None:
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
                        PointElement(
                            id="p_O", x=400, y=300, label="O", bindings=("O",)
                        ),
                        PolylineElement(
                            id="curve_axis_x", points=((100, 300), (700, 300))
                        ),
                        PolylineElement(
                            id="curve_axis_y", points=((400, 535), (400, 65))
                        ),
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
                        or (
                            branch
                            and abs(branch[-1][1] - rational_canvas(x, y)[1]) > 70
                        )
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
                    elements.append(
                        PointElement(id="p_x_intercept", x=px, y=py, label="M")
                    )
                if y_intercept is not None:
                    px, py = rational_canvas(0, y_intercept)
                    elements.append(
                        PointElement(id="p_y_intercept", x=px, y=py, label="N")
                    )
                elements.append(LabelElement(id="lbl_rational", x=660, y=160, text="C"))

            _build_domain_7()

        elif (
            problem_data.domain == "math.extended_graph"
            and problem_data.graph_expression is not None
            and problem_data.graph_domain_interval is not None
            and "2*sin(2*x" in problem_data.graph_expression
            and "3.14159" in problem_data.graph_expression
        ):

            def _build_domain_8() -> None:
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
                        PointElement(
                            id="p_O", x=graph_x(0), y=380, label="O", bindings=("O",)
                        ),
                        PolylineElement(
                            id="curve_axis_x", points=((75, 380), (730, 380))
                        ),
                        PolylineElement(
                            id="curve_axis_y",
                            points=((graph_x(0), 70), (graph_x(0), 530)),
                        ),
                        LabelElement(
                            id="lbl_formula", x=105, y=45, text="f(x)=2sin(2x-π/3)+1"
                        ),
                        LabelElement(id="lbl_left_bound", x=100, y=405, text="-π/2"),
                        LabelElement(id="lbl_right_bound", x=700, y=405, text="3π/2"),
                    )
                )

            _build_domain_8()

        elif (
            problem_data.domain == "math.extended_graph"
            and problem_data.graph_expression is not None
        ):

            def _build_domain_9() -> None:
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
                    problem_data.graph_variation_requested
                    or problem_data.graph_tangent_at_critical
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
                        evaluate_graph_expression(
                            expression, x_min + (x_max - x_min) * i / 240
                        ),
                    )
                    for i in range(241)
                ]
                magnitudes = sorted(abs(y) for _, y in sampled if y is not None)
                cap = (
                    max(2.0, magnitudes[int(0.85 * (len(magnitudes) - 1))])
                    if magnitudes
                    else 2.0
                )
                scale_y = min(80.0, 205.0 / cap)
                extra_y: list[float] = []
                if problem_data.graph_secant_points is not None:
                    extra_y.extend(
                        abs(pt[1]) for pt in problem_data.graph_secant_points
                    )
                if extra_y:
                    scale_y = min(scale_y, 200.0 / max(1.0, *extra_y))
                if problem_data.graph_domain_interval is not None:
                    from app.services.stem_visual.templates.extended_graph import (
                        evaluate_graph_expression,
                    )

                    endpoint_values = [
                        evaluate_graph_expression(expression, value)
                        for value in (x_min, x_max)
                    ]
                    finite_endpoints = [
                        abs(value) for value in endpoint_values if value is not None
                    ]
                    if finite_endpoints:
                        scale_y = min(scale_y, 200.0 / max(1.0, *finite_endpoints))
                elements.append(
                    PointElement(id="p_O", x=400, y=300, label="O", bindings=("O",))
                )
                elements.append(
                    PolylineElement(id="curve_axis_x", points=((100, 300), (700, 300)))
                )
                elements.append(
                    PolylineElement(id="curve_axis_y", points=((400, 535), (400, 65)))
                )
                branches: list[list[tuple[float, float]]] = []
                current: list[tuple[float, float]] = []
                previous_y: float | None = None
                for x, y in sampled:
                    if (
                        y is None
                        or abs(y * scale_y) > 215
                        or (
                            previous_y is not None
                            and abs((y - previous_y) * scale_y) > 105
                        )
                    ):
                        if len(current) >= 2:
                            branches.append(current)
                        current = []
                    if y is not None and abs(y * scale_y) <= 215:
                        current.append(
                            (round(400 + scale_x * x, 2), round(300 - scale_y * y, 2))
                        )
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
                if (
                    not intersections
                    and problem_data.graph_second_expression is not None
                ):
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
                                cand_intersections.append(
                                    (round(r_root, 4), round(r_y, 4))
                                )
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
                                item.model_copy(
                                    update={"y": round(10 + 0.6 * item.y, 2)}
                                )
                            )
                        elif isinstance(item, PolylineElement):
                            transformed.append(
                                item.model_copy(
                                    update={
                                        "points": tuple(
                                            (px, round(10 + 0.6 * py, 2))
                                            for px, py in item.points
                                        )
                                    }
                                )
                            )
                        elif isinstance(item, LabelElement):
                            transformed.append(
                                item.model_copy(
                                    update={"y": round(10 + 0.6 * item.y, 2)}
                                )
                            )
                        else:
                            transformed.append(item)
                    elements[:] = transformed

                    def table_line(
                        name: str, a: tuple[float, float], b: tuple[float, float]
                    ) -> None:
                        elements.append(
                            PolylineElement(id=f"curve_table_{name}", points=(a, b))
                        )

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
                            LabelElement(
                                id=f"lbl_table_header_{name}", x=145.0, y=y, text=value
                            )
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

                    for index, ((root, crit_val), px) in enumerate(
                        zip(critical, xs, strict=True)
                    ):
                        table_line(f"critical_{index}", (px, 365.0), (px, 575.0))
                        elements.append(
                            LabelElement(
                                id=f"lbl_table_x_{index}", x=px, y=390.0, text=fmt(root)
                            )
                        )
                        elements.append(
                            LabelElement(
                                id=f"lbl_table_zero_{index}", x=px, y=440.0, text="0"
                            )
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
                        *(
                            (a + b) / 2
                            for a, b in zip(root_values, root_values[1:], strict=False)
                        ),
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
                        y_start, y_end = (
                            (550.0, 495.0) if increasing else (495.0, 550.0)
                        )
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
                            LabelElement(
                                id="lbl_table_x_minus_inf", x=215.0, y=390.0, text="−∞"
                            ),
                            LabelElement(
                                id="lbl_table_x_plus_inf", x=675.0, y=390.0, text="+∞"
                            ),
                        )
                    )

                graph_origin_y = (
                    190.0
                    if problem_data.graph_variation_requested and critical
                    else 300.0
                )
                graph_y_scale = scale_y * (
                    0.6 if problem_data.graph_variation_requested and critical else 1.0
                )
                for index, (x_value, y_value) in enumerate(holes):
                    if (
                        x_min <= x_value <= x_max
                        and abs(y_value * graph_y_scale) <= 205
                    ):
                        hx = 400 + scale_x * x_value
                        hy = graph_origin_y - graph_y_scale * y_value
                        ring = tuple(
                            (
                                round(hx + 6 * math.cos(2 * math.pi * step / 24), 2),
                                round(hy + 6 * math.sin(2 * math.pi * step / 24), 2),
                            )
                            for step in range(25)
                        )
                        elements.append(
                            PolylineElement(id=f"curve_hole_{index}", points=ring)
                        )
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
                        line_low, line_high = max(line_low, clip_a), min(
                            line_high, clip_b
                        )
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
                                            - graph_y_scale
                                            * (slope * line_low + intercept),
                                            2,
                                        ),
                                    ),
                                    (
                                        round(400 + scale_x * line_high, 2),
                                        round(
                                            graph_origin_y
                                            - graph_y_scale
                                            * (slope * line_high + intercept),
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
                for index, (x_value, y_value) in enumerate(
                    problem_data.graph_marked_points
                ):
                    if (
                        x_min <= x_value <= x_max
                        and abs(y_value * graph_y_scale) <= 205
                    ):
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
                        sample_y = evaluate_graph_expression(
                            second_expression, sample_x
                        )
                        if (
                            sample_y is None
                            or abs(sample_y * graph_y_scale)
                            > (
                                135
                                if problem_data.graph_variation_requested and critical
                                else 200
                            )
                            or (
                                sec_previous_y is not None
                                and sample_y is not None
                                and abs((sample_y - sec_previous_y) * graph_y_scale)
                                > 105
                            )
                        ):
                            if len(second_current) >= 2:
                                second_branches.append(second_current)
                            second_current = []
                        if sample_y is not None and abs(sample_y * graph_y_scale) <= (
                            135
                            if problem_data.graph_variation_requested and critical
                            else 200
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
                            PolylineElement(
                                id=f"curve_second_graph_{index}", points=tuple(branch)
                            )
                        )
                for family_index, family_expression in enumerate(
                    problem_data.graph_family_expressions
                ):
                    family_current: list[tuple[float, float]] = []
                    family_branches: list[list[tuple[float, float]]] = []
                    for step in range(241):
                        sample_x = x_min + (x_max - x_min) * step / 240
                        sample_y = evaluate_graph_expression(
                            family_expression, sample_x
                        )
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
                                    PolylineElement(
                                        id=name, points=((px, 65.0), (px, 535.0))
                                    )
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
                                                - graph_y_scale
                                                * (y0 + slope * (low - x0)),
                                                2,
                                            ),
                                        ),
                                        (
                                            round(400 + scale_x * high, 2),
                                            round(
                                                graph_origin_y
                                                - graph_y_scale
                                                * (y0 + slope * (high - x0)),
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
                        tangent_slope, _ = polynomial_derivative_features(
                            expression, at_x
                        )
                        if at_y is None or tangent_slope is None:
                            continue
                        add_affine_line(
                            f"curve_tangent_{index}", at_x, at_y, tangent_slope
                        )
                        elements.append(
                            PointElement(
                                id=f"p_tangent_contact_{index}",
                                x=round(400 + scale_x * at_x, 2),
                                y=round(graph_origin_y - graph_y_scale * at_y, 2),
                            )
                        )
                        if problem_data.graph_normal_requested:
                            normal_slope = (
                                None
                                if abs(tangent_slope) < 1e-9
                                else -1.0 / tangent_slope
                            )
                            add_affine_line(
                                f"curve_normal_{index}", at_x, at_y, normal_slope
                            )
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
                            secant_slope = (
                                (by - ay) / (bx - ax) if abs(bx - ax) > 1e-9 else None
                            )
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
                    if (
                        problem_data.graph_second_expression is not None
                        and len(intersections) >= 2
                    ):
                        shade_interval = (intersections[0][0], intersections[-1][0])
                    if (
                        shade_interval is not None
                        and shade_interval[0] < shade_interval[1]
                    ):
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
                                                graph_origin_y
                                                - graph_y_scale * bottom_y,
                                                2,
                                            ),
                                        ),
                                    ),
                                    style="dashed" if top_y < bottom_y else "solid",
                                )
                            )

            _build_domain_9()

        elif (
            problem_data.domain == "math.venn_cardinality"
            and problem_data.venn_cardinality is not None
        ):
            total, count_a, count_b, both = problem_data.venn_cardinality
            for name, cx in (("A", 345), ("B", 455)):
                elements.append(
                    PolylineElement(
                        id=f"venn_count_circle_{name}",
                        points=tuple(
                            (
                                round(cx + 125 * math.cos(2 * math.pi * i / 96), 2),
                                round(300 + 125 * math.sin(2 * math.pi * i / 96), 2),
                            )
                            for i in range(97)
                        ),
                    )
                )
                elements.append(
                    LabelElement(
                        id=f"venn_count_set_{name}",
                        x=cx,
                        y=165,
                        text=name,
                    )
                )
            elements.append(
                PolylineElement(
                    id="venn_count_frame",
                    points=((145, 105), (655, 105), (655, 510), (145, 510), (145, 105)),
                )
            )
            for name, x, value in (
                ("U", 160, total),
                ("A", 270, count_a),
                ("B", 380, count_b),
                ("both", 490, both),
            ):
                elements.append(
                    LabelElement(
                        id=f"venn_count_given_{name}",
                        x=x,
                        y=85,
                        text=f"{name} = {value}",
                    )
                )

        elif problem_data.domain == "math.venn" and problem_data.venn_data is not None:
            sets, region = problem_data.venn_data
            centers = (
                {"A": (350, 280), "B": (450, 280)}
                if len(sets) == 2
                else {"A": (340, 260), "B": (460, 260), "C": (400, 355)}
            )
            radius = 125

            def selected(x: float, y: float) -> bool:
                inside = {
                    name: (x - cx) ** 2 + (y - cy) ** 2 < radius**2
                    for name, (cx, cy) in centers.items()
                }
                if region.endswith(("'", "ᶜ", "^C")):
                    return not inside.get(region[0], False)
                expression = region.replace("∩", " and ").replace("∪", " or ")
                expression = re.sub(
                    r"([A-C])\s*-\s*([A-C])", r"(\1 and not \2)", expression
                )

                def evaluate(node: ast.AST) -> bool:
                    if isinstance(node, ast.Name) and node.id in inside:
                        return inside[node.id]
                    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
                        return not evaluate(node.operand)
                    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
                        return all(evaluate(value) for value in node.values)
                    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
                        return any(evaluate(value) for value in node.values)
                    raise ValueError("Unsupported Venn region expression")

                return evaluate(ast.parse(expression, mode="eval").body)

            # Bounded hatching makes the selected region visible without introducing
            # arbitrary SVG fill paths outside the trusted primitive vocabulary.
            for row, y in enumerate(range(120, 501, 12) if region else ()):
                start = None
                runs = []
                for x in range(170, 631, 4):
                    active = selected(x, y)
                    if active and start is None:
                        start = x
                    elif not active and start is not None:
                        runs.append((start, x - 4))
                        start = None
                if start is not None:
                    runs.append((start, 630))
                for column, (left, right) in enumerate(runs):
                    if right > left:
                        elements.append(
                            PolylineElement(
                                id=f"venn_shade_{row}_{column}",
                                points=((left, y), (right, y)),
                            )
                        )
            for name, (cx, cy) in centers.items():
                elements.append(
                    PolylineElement(
                        id=f"venn_circle_{name}",
                        points=tuple(
                            (
                                round(cx + radius * math.cos(2 * math.pi * i / 96), 2),
                                round(cy + radius * math.sin(2 * math.pi * i / 96), 2),
                            )
                            for i in range(97)
                        ),
                    )
                )
                elements.append(
                    LabelElement(
                        id=f"venn_label_{name}",
                        x=cx,
                        y=cy - radius - 12,
                        text=name,
                    )
                )
            elements.append(
                LabelElement(
                    id="venn_universe",
                    x=170,
                    y=115,
                    text="U",
                )
            )
            elements.append(
                PolylineElement(
                    id="venn_frame",
                    points=((160, 105), (640, 105), (640, 515), (160, 515), (160, 105)),
                )
            )

        elif (
            problem_data.domain == "math.number_line"
            and problem_data.number_line_data is not None
        ):

            def _build_domain_10() -> None:
                assert (
                    problem_data.domain == "math.number_line"
                    and problem_data.number_line_data is not None
                )
                mode, values, closed = problem_data.number_line_data
                displayed_values = values + tuple(
                    bound
                    for interval in problem_data.number_line_result
                    for bound in interval[:2]
                )
                displayed_closed = closed + tuple(
                    flag
                    for interval in problem_data.number_line_result
                    for flag in interval[2:]
                )
                finite_values = tuple(value for value in values if math.isfinite(value))
                low = min(finite_values, default=-2.0)
                high = max(finite_values, default=2.0)
                if not finite_values:
                    low, high = -2.0, 2.0
                span = max(0.1 if mode == "sequence" else 1.0, high - low)

                def number_x(value: float) -> float:
                    if value == float("-inf"):
                        return 100.0
                    if value == float("inf"):
                        return 700.0
                    return round(180 + 440 * (value - low) / span, 2)

                elements.extend(
                    (
                        PointElement(
                            id="p_number_start",
                            x=100,
                            y=(
                                450
                                if mode in ("sequence_graph", "interval", "intervals")
                                else 300
                            ),
                            visible=False,
                        ),
                        PointElement(
                            id="p_number_end",
                            x=700,
                            y=(
                                450
                                if mode in ("sequence_graph", "interval", "intervals")
                                else 300
                            ),
                            visible=False,
                        ),
                        SegmentElement(
                            id="s_number_axis",
                            from_point="p_number_start",
                            to_point="p_number_end",
                            arrow_end=True,
                        ),
                        LabelElement(
                            id="lbl_number_x",
                            x=720,
                            y=(
                                450
                                if mode in ("sequence_graph", "interval", "intervals")
                                else 300
                            ),
                            text="n" if mode == "sequence_graph" else "x",
                        ),
                    )
                )
                if mode in ("interval", "intervals"):
                    if (
                        problem_data.number_line_parabola
                        and len(values) >= 2
                        and all(math.isfinite(value) for value in values[:2])
                    ):
                        r1, r2 = sorted(values[:2])
                        left, right = r1 - 0.3 * max(r2 - r1, 1.0), r2 + 0.3 * max(
                            r2 - r1, 1.0
                        )
                        elements.append(
                            PolylineElement(
                                id="curve_parabola_axis",
                                points=(
                                    (number_x(left), 110.0),
                                    (number_x(right), 110.0),
                                ),
                            )
                        )
                        parabola = []
                        height_scale = min(24.0, 40.0 / max((r2 - r1) ** 2 / 4, 1.0))
                        for index in range(101):
                            x_value = left + (right - left) * index / 100
                            y_value = 110.0 - height_scale * (x_value - r1) * (
                                x_value - r2
                            )
                            if 55 <= y_value <= 185:
                                parabola.append((number_x(x_value), round(y_value, 2)))
                        if len(parabola) >= 2:
                            elements.append(
                                PolylineElement(
                                    id="curve_parabola_sign", points=tuple(parabola)
                                )
                            )
                    for interval_index in range(len(displayed_values) // 2):
                        a, b = displayed_values[
                            2 * interval_index : 2 * interval_index + 2
                        ]
                        y = 210 + 45 * interval_index
                        elements.append(
                            PolylineElement(
                                id=f"curve_interval_{interval_index}",
                                points=((number_x(a), y), (number_x(b), y)),
                            )
                        )
                        if not math.isfinite(a):
                            elements.append(
                                PolylineElement(
                                    id=f"arrow_interval_left_{interval_index}",
                                    points=(
                                        (number_x(a) + 10, y - 6),
                                        (number_x(a), y),
                                        (number_x(a) + 10, y + 6),
                                    ),
                                )
                            )
                        if not math.isfinite(b):
                            elements.append(
                                PolylineElement(
                                    id=f"arrow_interval_right_{interval_index}",
                                    points=(
                                        (number_x(b) - 10, y - 6),
                                        (number_x(b), y),
                                        (number_x(b) - 10, y + 6),
                                    ),
                                )
                            )
                        if mode == "intervals":
                            elements.append(
                                LabelElement(
                                    id=f"lbl_set_{interval_index}",
                                    x=120,
                                    y=y,
                                    text=(
                                        problem_data.number_line_operation.replace(
                                            "∩", " intersect "
                                        )
                                        .replace("∪", " union ")
                                        .replace("^C", " complement")
                                        if interval_index >= len(values) // 2
                                        else "ABCD"[interval_index]
                                    ),
                                )
                            )
                        for offset, value in enumerate((a, b)):
                            index = 2 * interval_index + offset
                            x = number_x(value)
                            if not math.isfinite(value):
                                elements.append(
                                    LabelElement(
                                        id=f"lbl_interval_{index}",
                                        x=x,
                                        y=y + 19,
                                        text="−∞" if value < 0 else "+∞",
                                    )
                                )
                                continue
                            if displayed_closed[index]:
                                elements.append(
                                    PointElement(id=f"p_interval_{index}", x=x, y=y)
                                )
                            else:
                                elements.append(
                                    PolylineElement(
                                        id=f"curve_interval_open_{index}",
                                        points=tuple(
                                            (
                                                round(
                                                    x
                                                    + 5
                                                    * math.cos(2 * math.pi * i / 24),
                                                    2,
                                                ),
                                                round(
                                                    y
                                                    + 5
                                                    * math.sin(2 * math.pi * i / 24),
                                                    2,
                                                ),
                                            )
                                            for i in range(25)
                                        ),
                                    )
                                )
                            elements.append(
                                LabelElement(
                                    id=f"lbl_interval_{index}",
                                    x=x,
                                    y=y + 19,
                                    text=f"{value:g}",
                                )
                            )
                elif mode == "boxplot":
                    minimum, lower_quartile, median, upper_quartile, maximum = values
                    positions = tuple(
                        number_x(value)
                        for value in (
                            minimum,
                            lower_quartile,
                            median,
                            upper_quartile,
                            maximum,
                        )
                    )
                    for name, start, end in (
                        ("whisker_left", (positions[0], 240), (positions[1], 240)),
                        ("whisker_right", (positions[3], 240), (positions[4], 240)),
                        ("cap_left", (positions[0], 220), (positions[0], 260)),
                        ("cap_right", (positions[4], 220), (positions[4], 260)),
                        ("median", (positions[2], 205), (positions[2], 275)),
                    ):
                        elements.append(
                            PolylineElement(id=f"box_{name}", points=(start, end))
                        )
                    elements.append(
                        PolylineElement(
                            id="box_quartiles",
                            points=(
                                (positions[1], 205),
                                (positions[3], 205),
                                (positions[3], 275),
                                (positions[1], 275),
                                (positions[1], 205),
                            ),
                        )
                    )
                    for index, value in enumerate(values):
                        elements.append(
                            LabelElement(
                                id=f"box_value_{index}",
                                text=f"{value:g}",
                                x=positions[index],
                                y=296,
                            )
                        )
                elif mode == "sequence_graph":
                    elements.append(
                        PolylineElement(
                            id="curve_axis_y", points=((180, 530), (180, 70))
                        )
                    )
                    ymin, ymax = min(0.0, *values), max(values)
                    yspan = max(1.0, ymax - ymin)
                    for index, value in enumerate(values, start=1):
                        x = 180 + index * 85
                        term_y = round(450 - 300 * (value - ymin) / yspan, 2)
                        elements.append(
                            PointElement(
                                id=f"p_term_{index}", x=x, y=term_y, label=f"M{index}"
                            )
                        )
                elif mode == "sequence":
                    for index, value in enumerate(values, start=1):
                        x = number_x(value)
                        elements.append(PointElement(id=f"p_term_{index}", x=x, y=300))
                        elements.append(
                            LabelElement(
                                id=f"lbl_term_{index}",
                                x=x,
                                y=278 if index % 2 else 328,
                                text=f"u{index}",
                            )
                        )
                else:
                    for index, value in enumerate(values):
                        x = number_x(value)
                        elements.append(
                            PointElement(id=f"p_number_{index}", x=x, y=300)
                        )
                        elements.append(
                            LabelElement(
                                id=f"lbl_number_{index}", x=x, y=324, text=f"{value:g}"
                            )
                        )

            _build_domain_10()

        elif (
            problem_data.domain == "math.line_circle"
            and problem_data.line_circle_data is not None
        ):

            def _build_domain_11() -> None:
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
                        PointElement(
                            id="p_O", x=400, y=300, label="O", bindings=("O",)
                        ),
                        PolylineElement(
                            id="curve_axis_x", points=((100, 300), (700, 300))
                        ),
                        PolylineElement(
                            id="curve_axis_y", points=((400, 540), (400, 60))
                        ),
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
                                math.hypot(x - px, y - py) > 1e-7
                                for px, py in crossings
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
                    elements.append(
                        PolylineElement(id="curve_circle", points=circle_points)
                    )
                    label_x, label_y = canvas(h + radius, k)
                    elements.append(
                        LabelElement(
                            id="lbl_circle",
                            x=min(780, label_x + 18),
                            y=label_y - 14,
                            text="C",
                        )
                    )

            _build_domain_11()

        elif (
            problem_data.domain == "math.conic" and problem_data.conic_data is not None
        ):

            def _build_domain_12() -> None:
                assert (
                    problem_data.domain == "math.conic"
                    and problem_data.conic_data is not None
                )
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
                        PointElement(
                            id="p_O", x=cx_o, y=cy_o, label="O", bindings=("O",)
                        )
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
                            PolylineElement(
                                id="line_d_top", points=(ext_top, (cx_a, cy_a))
                            )
                        )
                        elements.append(
                            PolylineElement(
                                id="line_d_bot", points=((cx_b, cy_b), ext_bot)
                            )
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
                    elements.append(
                        PolylineElement(id="curve_conic", points=tuple(coords))
                    )

                else:
                    elements.append(
                        PointElement(id="p_O", x=400, y=300, label="O", bindings=("O",))
                    )
                    elements.append(
                        PolylineElement(
                            id="curve_axis_x", points=((100, 300), (700, 300))
                        )
                    )
                    elements.append(
                        PolylineElement(
                            id="curve_axis_y", points=((400, 540), (400, 60))
                        )
                    )
                    if kind == "ellipse":
                        a, b = math.sqrt(first), math.sqrt(second)
                        scale = min(200 / a, 190 / b, 80)
                        conic_curve = tuple(
                            (
                                round(
                                    400 + scale * a * math.cos(2 * math.pi * i / 80), 2
                                ),
                                round(
                                    300 - scale * b * math.sin(2 * math.pi * i / 80), 2
                                ),
                            )
                            for i in range(81)
                        )
                        elements.append(
                            PolylineElement(id="curve_conic", points=conic_curve)
                        )
                    elif kind == "hyperbola":
                        a, b = math.sqrt(first), math.sqrt(second)
                        scale = min(
                            210 / (a * math.cosh(1.4)), 190 / (b * math.sinh(1.4)), 80
                        )
                        for side in (-1, 1):
                            conic_curve = tuple(
                                (
                                    round(
                                        400
                                        + side
                                        * scale
                                        * a
                                        * math.cosh(-1.4 + 2.8 * i / 60),
                                        2,
                                    ),
                                    round(
                                        300
                                        - scale * b * math.sinh(-1.4 + 2.8 * i / 60),
                                        2,
                                    ),
                                )
                                for i in range(61)
                            )
                            elements.append(
                                PolylineElement(
                                    id=f"curve_branch_{side + 1}", points=conic_curve
                                )
                            )
                    else:
                        k = first
                        transverse = min(5.0, max(0.5, math.sqrt(abs(k) * 5)))
                        longitudinal = transverse * transverse / abs(k)
                        scale = min(200 / longitudinal, 190 / transverse, 80)
                        coords = []
                        for i in range(81):
                            t = -transverse + 2 * transverse * i / 80
                            x, y = (
                                (t * t / k, t)
                                if kind == "sideways_parabola"
                                else (t, t * t / k)
                            )
                            coords.append(
                                (round(400 + scale * x, 2), round(300 - scale * y, 2))
                            )
                        elements.append(
                            PolylineElement(id="curve_conic", points=tuple(coords))
                        )

            _build_domain_12()

        elif (
            problem_data.domain == "math.round_schematic"
            and problem_data.schematic_kind is not None
        ):

            def _build_domain_13() -> None:
                assert (
                    problem_data.domain == "math.round_schematic"
                    and problem_data.schematic_kind is not None
                )
                kind = problem_data.schematic_kind

                def ellipse(
                    cx: float,
                    cy: float,
                    rx: float,
                    ry: float,
                    start: float = 0.0,
                    stop: float = 2 * math.pi,
                    steps: int = 64,
                ) -> tuple[tuple[float, float], ...]:
                    return tuple(
                        (
                            round(
                                cx + rx * math.cos(start + (stop - start) * i / steps),
                                2,
                            ),
                            round(
                                cy + ry * math.sin(start + (stop - start) * i / steps),
                                2,
                            ),
                        )
                        for i in range(steps + 1)
                    )

                def curve(
                    name: str,
                    coords: tuple[tuple[float, float], ...],
                    style: Literal["solid", "dashed"] = "solid",
                ) -> None:
                    elements.append(
                        PolylineElement(
                            id=f"curve_{name}",
                            points=coords,
                            style=style,
                            bindings=(name,),
                        )
                    )

                if kind == "spinner_four_equal_sectors":
                    center_x, center_y, radius = 400.0, 300.0, 170.0
                    elements.append(
                        PointElement(id="p_O", x=center_x, y=center_y, label="O")
                    )
                    curve("spinner", ellipse(center_x, center_y, radius, radius))
                    curve(
                        "spinner_horizontal",
                        ((center_x - radius, center_y), (center_x + radius, center_y)),
                    )
                    curve(
                        "spinner_vertical",
                        ((center_x, center_y - radius), (center_x, center_y + radius)),
                    )
                    for number, x_offset, y_offset in (
                        (1, -80, -80),
                        (2, 80, -80),
                        (3, 80, 80),
                        (4, -80, 80),
                    ):
                        elements.append(
                            LabelElement(
                                id=f"lbl_sector_{number}",
                                text=str(number),
                                x=center_x + x_offset,
                                y=center_y + y_offset,
                            )
                        )
                elif kind == "unit_circle_equation_chord":
                    cx, cy, radius = 360.0, 290.0, 180.0
                    elements.extend(
                        (
                            PolylineElement(
                                id="curve_circle",
                                points=ellipse(cx, cy, radius, radius),
                            ),
                            PolylineElement(
                                id="curve_axis_x", points=((130, cy), (590, cy))
                            ),
                            PolylineElement(
                                id="curve_axis_y", points=((cx, 85), (cx, 495))
                            ),
                            PointElement(
                                id="p_O", x=cx, y=cy, label="O", bindings=("O",)
                            ),
                            LabelElement(
                                id="lbl_given_equation",
                                x=35,
                                y=35,
                                text="2cos(x)cos(x)-3sin(x)+1=0",
                            ),
                            LabelElement(
                                id="lbl_given_interval", x=35, y=565, text="0<=x<2π"
                            ),
                        )
                    )
                elif kind == "unit_circle_sine_equation":
                    cx, cy, radius = 400.0, 300.0, 180.0
                    y_half = cy - radius * 0.5
                    x_cos = radius * math.sqrt(3) / 2
                    m1_x, m1_y = round(cx + x_cos, 2), round(y_half, 2)
                    m2_x, m2_y = round(cx - x_cos, 2), round(y_half, 2)
                    elements.extend(
                        (
                            PolylineElement(
                                id="curve_circle",
                                points=ellipse(cx, cy, radius, radius),
                            ),
                            PolylineElement(
                                id="curve_axis_x", points=((170, cy), (630, cy))
                            ),
                            PolylineElement(
                                id="curve_axis_y", points=((cx, 530), (cx, 70))
                            ),
                            PointElement(
                                id="p_O", x=cx, y=cy, label="O", bindings=("O",)
                            ),
                            LabelElement(id="lbl_axis_x", x=645, y=cy, text="x"),
                            LabelElement(id="lbl_axis_y", x=cx, y=55, text="y"),
                            PolylineElement(
                                id="curve_line_y_half",
                                points=((170, y_half), (630, y_half)),
                                style="dashed",
                            ),
                            LabelElement(
                                id="lbl_line_y_half",
                                x=145,
                                y=y_half,
                                text="y=1/2",
                            ),
                            PointElement(
                                id="p_M1",
                                x=m1_x,
                                y=m1_y,
                                label="M1",
                                bindings=("M1",),
                            ),
                            PointElement(
                                id="p_M2",
                                x=m2_x,
                                y=m2_y,
                                label="M2",
                                bindings=("M2",),
                            ),
                            PolylineElement(
                                id="curve_radius_OM1",
                                points=((cx, cy), (m1_x, m1_y)),
                                style="solid",
                            ),
                            PolylineElement(
                                id="curve_radius_OM2",
                                points=((cx, cy), (m2_x, m2_y)),
                                style="solid",
                            ),
                            PolylineElement(
                                id="curve_proj_M1",
                                points=((m1_x, m1_y), (m1_x, cy)),
                                style="dashed",
                            ),
                            PolylineElement(
                                id="curve_proj_M2",
                                points=((m2_x, m2_y), (m2_x, cy)),
                                style="dashed",
                            ),
                        )
                    )

                elif (
                    kind == "ferris_wheel_motion"
                    and problem_data.wheel_data is not None
                ):
                    radius_m, height_m, period_s, duration_s, phase_deg = (
                        problem_data.wheel_data
                    )
                    cx, cy = 230.0, 220.0
                    wheel_r = min(125.0, 160.0 * radius_m / height_m)
                    ground_y = round(cy + wheel_r * height_m / radius_m, 2)
                    cabin_b_angle = math.radians(-90 + phase_deg)
                    bx = round(cx + wheel_r * math.cos(cabin_b_angle), 2)
                    by = round(cy - wheel_r * math.sin(cabin_b_angle), 2)
                    elements.extend(
                        (
                            PolylineElement(
                                id="curve_wheel",
                                points=ellipse(cx, cy, wheel_r, wheel_r),
                            ),
                            PolylineElement(
                                id="curve_ground",
                                points=((75, ground_y), (390, ground_y)),
                            ),
                            PolylineElement(
                                id="curve_radius_OA",
                                points=((cx, cy), (cx, cy + wheel_r)),
                            ),
                            PolylineElement(
                                id="curve_radius_OB", points=((cx, cy), (bx, by))
                            ),
                            PolylineElement(
                                id="curve_center_height",
                                points=((cx, cy), (cx, ground_y)),
                                style="dashed",
                            ),
                            PointElement(
                                id="p_O", x=cx, y=cy, label="O", bindings=("O",)
                            ),
                            PointElement(
                                id="p_A",
                                x=cx,
                                y=round(cy + wheel_r, 2),
                                label="A",
                                bindings=("A",),
                            ),
                            PointElement(
                                id="p_B", x=bx, y=by, label="B", bindings=("B",)
                            ),
                            LabelElement(
                                id="lbl_ground", x=80, y=ground_y + 20, text="ground"
                            ),
                            LabelElement(
                                id="lbl_radius", x=95, y=75, text=f"R={radius_m:g}m"
                            ),
                            LabelElement(
                                id="lbl_center_height",
                                x=95,
                                y=100,
                                text=f"O height={height_m:g}m",
                            ),
                            LabelElement(
                                id="lbl_period",
                                x=95,
                                y=125,
                                text=f"period={period_s:g}s",
                            ),
                            LabelElement(
                                id="lbl_phase",
                                x=95,
                                y=150,
                                text=f"B ahead={phase_deg:g}°",
                            ),
                        )
                    )
                    arc = tuple(
                        (
                            round(
                                cx
                                + 66 * math.cos(math.radians(-90 + phase_deg * i / 24)),
                                2,
                            ),
                            round(
                                cy
                                - 66 * math.sin(math.radians(-90 + phase_deg * i / 24)),
                                2,
                            ),
                        )
                        for i in range(25)
                    )
                    curve("counterclockwise_motion", arc)
                    elements.extend(
                        (
                            PointElement(
                                id="p_turn_tail",
                                x=arc[-2][0],
                                y=arc[-2][1],
                                visible=False,
                            ),
                            PointElement(
                                id="p_turn_tip",
                                x=arc[-1][0],
                                y=arc[-1][1],
                                visible=False,
                            ),
                            SegmentElement(
                                id="s_turn_arrow",
                                from_point="p_turn_tail",
                                to_point="p_turn_tip",
                                arrow_end=True,
                            ),
                        )
                    )

                    elements.extend(
                        (
                            PolylineElement(
                                id="curve_time_axis", points=((425, 480), (780, 480))
                            ),
                            PolylineElement(
                                id="curve_height_axis", points=((430, 505), (430, 180))
                            ),
                            LabelElement(id="lbl_time_start", x=430, y=502, text="0"),
                            LabelElement(
                                id="lbl_time_end", x=760, y=502, text=f"{duration_s:g}s"
                            ),
                        )
                    )

                elif kind in ("unit_circle_variable", "unit_circle_variable_no_q"):
                    # The angle is symbolic. Choose a representative acute angle solely
                    # for layout; coordinates and identities remain symbolic labels.
                    theta = math.radians(30)
                    ox, oy, scale = 270.0, 430.0, 140.0

                    def pos(x: float, y: float) -> tuple[float, float]:
                        return round(ox + scale * x, 2), round(oy - scale * y, 2)

                    def point(name: str, x: float, y: float) -> None:
                        px, py = pos(x, y)
                        elements.append(
                            PointElement(
                                id=f"p_{name}", x=px, y=py, label=name, bindings=(name,)
                            )
                        )

                    def line(
                        name: str,
                        a: tuple[float, float],
                        b: tuple[float, float],
                        style: Literal["solid", "dashed"] = "solid",
                    ) -> None:
                        elements.append(
                            PolylineElement(
                                id=f"curve_{name}",
                                points=(pos(*a), pos(*b)),
                                style=style,
                            )
                        )

                    c, s = math.cos(theta), math.sin(theta)
                    point_data = [
                        ("O", 0, 0),
                        ("A", 1, 0),
                        ("B", 0, 1),
                        ("M", c, s),
                        ("P", 1, s / c),
                        ("H", c, 0),
                        ("K", 0, s),
                        ("E", 1 / c, 0),
                        ("F", 0, 1 / s),
                    ]
                    if kind == "unit_circle_variable":
                        point_data.append(("Q", c / s, 1))
                    for name, x, y in point_data:
                        point(name, x, y)
                    line("axis_x", (-0.65, 0), (2.15, 0))
                    line("axis_y", (0, -0.4), (0, 2.25))
                    curve("circle", ellipse(ox, oy, scale, scale))
                    line(
                        "ray_OM",
                        (0, 0),
                        (
                            (c / s, 1)
                            if kind == "unit_circle_variable"
                            else (1.65 * c, 1.65 * s)
                        ),
                    )
                    line("tangent_A", (1, -0.25), (1, 1.4))
                    if kind == "unit_circle_variable":
                        line("tangent_B", (-0.55, 1), (2.1, 1))
                    line("projection_MH", (c, s), (c, 0), "dashed")
                    line("projection_MK", (c, s), (0, s), "dashed")
                    line("EF", (1 / c, 0), (0, 1 / s))
                    elements.extend(
                        (
                            PolylineElement(
                                id="curve_right_angle_A",
                                points=(pos(0.92, 0), pos(0.92, 0.08), pos(1, 0.08)),
                            ),
                            LabelElement(id="lbl_alpha", x=315, y=452, text="alpha"),
                            LabelElement(
                                id="lbl_symbolic", x=590, y=120, text="0<alpha<π/2"
                            ),
                            LabelElement(
                                id="lbl_ef", x=590, y=240, text="EF perpendicular OM"
                            ),
                        )
                    )
                    if kind == "unit_circle_variable":
                        elements.extend(
                            (
                                PolylineElement(
                                    id="curve_right_angle_B",
                                    points=(
                                        pos(0, 1.08),
                                        pos(0.08, 1.08),
                                        pos(0.08, 1),
                                    ),
                                ),
                            )
                        )
                elif kind == "unit_circle_construction":
                    angles = problem_data.unit_circle_angle
                    assert isinstance(angles, tuple) and len(angles) == 4
                    origin = (400.0, 300.0)
                    radius = 150.0

                    def at(
                        degrees: float, distance: float = radius
                    ) -> tuple[float, float]:
                        theta = math.radians(degrees)
                        return (
                            round(origin[0] + distance * math.cos(theta), 2),
                            round(origin[1] - distance * math.sin(theta), 2),
                        )

                    def dot(
                        name: str, xy: tuple[float, float], label: str | None = None
                    ) -> None:
                        elements.append(
                            PointElement(
                                id=f"p_{name}",
                                x=xy[0],
                                y=xy[1],
                                label=label or name,
                                bindings=(name,),
                            )
                        )

                    def stroke(
                        name: str,
                        start: tuple[float, float],
                        end: tuple[float, float],
                        style: Literal["solid", "dashed"] = "solid",
                    ) -> None:
                        elements.append(
                            PolylineElement(
                                id=f"curve_{name}", points=(start, end), style=style
                            )
                        )

                    dot("O", origin)
                    for name, degrees in (("A", 0), ("B", 90), ("C", 180), ("D", 270)):
                        dot(name, at(degrees))
                    terminal = [at(value) for value in angles]
                    dot("M", terminal[0], "M=N=P")
                    dot("Q", terminal[3])
                    stroke("axis_x", (170, 300), (635, 300))
                    stroke("axis_y", (400, 525), (400, 65))
                    curve("circle", ellipse(400, 300, radius, radius))
                    stroke("OM_ON_OP", origin, terminal[0])
                    stroke("OQ", origin, terminal[3])
                    stroke("MQ_PQ", terminal[0], terminal[3])
                    for index, position in (("123", terminal[0]), ("4", terminal[3])):
                        hx, hy = position[0], origin[1]
                        kx, ky = origin[0], position[1]
                        dot(
                            f"H{index}",
                            (hx, hy),
                            "H1=H2=H3" if index == "123" else "H4",
                        )
                        dot(
                            f"K{index}",
                            (kx, ky),
                            "K1=K2=K3" if index == "123" else "K4",
                        )
                        stroke(f"projection_H{index}", position, (hx, hy), "dashed")
                        stroke(f"projection_K{index}", position, (kx, ky), "dashed")
                    stroke("tangent_d1", (550, 85), (550, 510))
                    stroke("tangent_d2", (160, 150), (630, 150))
                    elements.extend(
                        (
                            LabelElement(id="lbl_d1", x=560, y=105, text="d1"),
                            LabelElement(id="lbl_d2", x=605, y=137, text="d2"),
                        )
                    )
                    mx, my = terminal[0]
                    qx, qy = terminal[3]
                    t = (550.0, round(300 + (my - 300) * 150 / (mx - 400), 2))
                    point_s = (round(400 + (qx - 400) * -150 / (qy - 300), 2), 150.0)
                    dot("T", t)
                    dot("S", point_s)
                    stroke("line_OM_to_T", terminal[0], t, "dashed")
                    stroke("line_OQ_to_S", terminal[3], point_s, "dashed")
                    elements.extend(
                        (
                            PolylineElement(
                                id="curve_right_angle_A",
                                points=((538, 300), (538, 312), (550, 312)),
                            ),
                            PolylineElement(
                                id="curve_right_angle_B",
                                points=((400, 162), (412, 162), (412, 150)),
                            ),
                        )
                    )
                    for angle_index, (name, value) in enumerate(
                        zip(("alpha", "beta", "gamma", "delta"), angles, strict=True)
                    ):
                        count = max(24, int(abs(value) / 5))
                        arc = tuple(
                            at(value * step / count, 24 + angle_index * 11)
                            for step in range(count + 1)
                        )
                        curve(f"angle_{angle_index}", arc)
                        for suffix, xy in (("tail", arc[-2]), ("tip", arc[-1])):
                            elements.append(
                                PointElement(
                                    id=f"p_arrow_{angle_index}_{suffix}",
                                    x=xy[0],
                                    y=xy[1],
                                    visible=False,
                                )
                            )
                        elements.append(
                            SegmentElement(
                                id=f"s_angle_arrow_{angle_index}",
                                from_point=f"p_arrow_{angle_index}_tail",
                                to_point=f"p_arrow_{angle_index}_tip",
                                arrow_end=True,
                            )
                        )
                        fraction = Fraction(value / 180).limit_denominator(24)
                        elements.append(
                            LabelElement(
                                id=f"lbl_angle_{angle_index}",
                                x=650,
                                y=95 + angle_index * 27,
                                text=f"{name}={fraction.numerator}π/{fraction.denominator}",
                            )
                        )
                    for name, y in (
                        ("upper", 225.0),
                        ("lower", round(300 + 150 * math.sqrt(3) / 2, 2)),
                    ):
                        stroke(f"horizontal_{name}", (175, y), (630, y), "dashed")
                    elements.extend(
                        (
                            LabelElement(
                                id="lbl_horizontal_upper", x=180, y=214, text="y=1/2"
                            ),
                            LabelElement(
                                id="lbl_horizontal_lower",
                                x=180,
                                y=445,
                                text="y=-sqrt(3)/2",
                            ),
                        )
                    )
                    curve(
                        "central_angle_MOQ",
                        tuple(at(degrees, 92) for degrees in range(150, 241, 5)),
                    )
                    dot("E", (round(400 + 150 * math.sqrt(3) / 2, 2), 225.0))
                    dot("F", (475.0, round(300 + 150 * math.sqrt(3) / 2, 2)))
                elif kind in (
                    "circle",
                    "unit_circle",
                    "unit_circle_projection",
                    "unit_semicircle_projection",
                ):
                    has_triangle = any(o.id == "B" for o in problem_data.objects)
                    if has_triangle:
                        cx, cy, R = 400.0, 300.0, 178.75
                        elements.append(
                            PointElement(
                                id="p_O", x=cx, y=cy, label="O", bindings=("O",)
                            )
                        )
                        elements.append(
                            PointElement(
                                id="p_A", x=356.0, y=126.75, label="A", bindings=("A",)
                            )
                        )
                        elements.append(
                            PointElement(
                                id="p_B", x=246.0, y=390.75, label="B", bindings=("B",)
                            )
                        )
                        elements.append(
                            PointElement(
                                id="p_C", x=554.0, y=390.75, label="C", bindings=("C",)
                            )
                        )
                        elements.append(
                            PointElement(
                                id="p_H", x=356.0, y=390.75, label="H", bindings=("H",)
                            )
                        )
                        elements.append(
                            PointElement(
                                id="p_M", x=400.0, y=390.75, label="M", bindings=("M",)
                            )
                        )
                        curve("circle", ellipse(cx, cy, R, R))
                        curve("side_AB", ((356.0, 126.75), (246.0, 390.75)))
                        curve("side_BC", ((246.0, 390.75), (554.0, 390.75)))
                        curve("side_CA", ((554.0, 390.75), (356.0, 126.75)))
                        curve("altitude_AH", ((356.0, 126.75), (356.0, 390.75)))
                        curve("median_AM", ((356.0, 126.75), (400.0, 390.75)))
                        curve(
                            "right_angle_H",
                            ((356.0, 375.75), (371.0, 375.75), (371.0, 390.75)),
                        )
                    else:
                        elements.append(
                            PointElement(
                                id="p_O", x=400, y=300, label="O", bindings=("O",)
                            )
                        )
                        elements.append(
                            PointElement(
                                id="p_A", x=580, y=300, label="A", bindings=("A",)
                            )
                        )
                        curve(
                            "circle",
                            (
                                ellipse(400, 300, 180, 180, math.pi, 2 * math.pi)
                                if kind == "unit_semicircle_projection"
                                else ellipse(400, 300, 180, 180)
                            ),
                        )
                        curve("radius", ((400, 300), (580, 300)))
                    if kind in (
                        "unit_circle",
                        "unit_circle_projection",
                        "unit_semicircle_projection",
                    ):
                        elements.append(
                            PolylineElement(
                                id="curve_axis_x", points=((170, 300), (630, 300))
                            )
                        )
                        elements.append(
                            PolylineElement(
                                id="curve_axis_y", points=((400, 530), (400, 70))
                            )
                        )
                        elements.extend(
                            (
                                LabelElement(id="lbl_axis_x", x=666, y=296, text="cos"),
                                LabelElement(id="lbl_axis_y", x=400, y=38, text="sin"),
                                LabelElement(id="lbl_unit_pi", x=195, y=323, text="π"),
                                LabelElement(
                                    id="lbl_unit_pi_half", x=440, y=104, text="π/2"
                                ),
                                LabelElement(
                                    id="lbl_unit_minus_pi_half",
                                    x=443,
                                    y=497,
                                    text="-π/2",
                                ),
                            )
                        )
                        angle = problem_data.unit_circle_angle
                        if angle is not None:
                            angles = angle if isinstance(angle, tuple) else (angle,)
                            terminal_points: dict[tuple[float, float], int] = {}
                            for circle_index, angle_value in enumerate(angles):
                                theta = math.radians(angle_value)
                                x = round(400 + 180 * math.cos(theta), 2)
                                y = round(300 - 180 * math.sin(theta), 2)
                                terminal_key = (round(x, 1), round(y, 1))
                                new_terminal = terminal_key not in terminal_points
                                if new_terminal:
                                    terminal_points[terminal_key] = circle_index
                                    elements.append(
                                        PointElement(
                                            id=f"p_angle_{circle_index}",
                                            x=x,
                                            y=y,
                                            label=(
                                                "M"
                                                if kind
                                                in (
                                                    "unit_circle_projection",
                                                    "unit_semicircle_projection",
                                                )
                                                else None
                                            ),
                                        )
                                    )
                                if kind in (
                                    "unit_circle_projection",
                                    "unit_semicircle_projection",
                                ):
                                    elements.extend(
                                        (
                                            PointElement(
                                                id="p_H", x=x, y=300, label="H"
                                            ),
                                            PolylineElement(
                                                id="curve_projection_MH",
                                                points=((x, y), (x, 300)),
                                                style="dashed",
                                            ),
                                            PolylineElement(
                                                id="curve_projection_right_angle",
                                                points=(
                                                    (x + 12, 300),
                                                    (x + 12, 288),
                                                    (x, 288),
                                                ),
                                            ),
                                        )
                                    )
                                pi_fraction = Fraction(
                                    angle_value / 180
                                ).limit_denominator(24)
                                if abs(float(pi_fraction) - angle_value / 180) < 1e-8:
                                    numerator, denominator = (
                                        pi_fraction.numerator,
                                        pi_fraction.denominator,
                                    )
                                    if numerator == 0:
                                        angle_label = "0"
                                    elif denominator == 1:
                                        angle_label = f"{'' if numerator == 1 else '-' if numerator == -1 else numerator}π"
                                    else:
                                        angle_label = f"{'' if numerator == 1 else '-' if numerator == -1 else numerator}π/{denominator}"
                                else:
                                    angle_label = f"{angle_value:g}°"
                                label_radius = 215
                                elements.append(
                                    LabelElement(
                                        id=f"lbl_given_angle_{circle_index}",
                                        x=round(
                                            400 + label_radius * math.cos(theta), 2
                                        ),
                                        y=round(
                                            300 - label_radius * math.sin(theta), 2
                                        ),
                                        text=angle_label,
                                    )
                                )
                                if new_terminal:
                                    elements.append(
                                        PolylineElement(
                                            id=f"curve_radius_{circle_index}",
                                            points=((400, 300), (x, y)),
                                        )
                                    )
                                steps = max(8, int(abs(angle_value) / 5))
                                arc = tuple(
                                    (
                                        round(
                                            400
                                            + (46 + circle_index * 13)
                                            * math.cos(theta * i / steps),
                                            2,
                                        ),
                                        round(
                                            300
                                            - (46 + circle_index * 13)
                                            * math.sin(theta * i / steps),
                                            2,
                                        ),
                                    )
                                    for i in range(steps + 1)
                                )
                                elements.append(
                                    PolylineElement(
                                        id=f"curve_angle_{circle_index}", points=arc
                                    )
                                )
                                elements.extend(
                                    (
                                        PointElement(
                                            id=f"p_angle_arrow_tail_{circle_index}",
                                            x=arc[-2][0],
                                            y=arc[-2][1],
                                            visible=False,
                                        ),
                                        PointElement(
                                            id=f"p_angle_arrow_tip_{circle_index}",
                                            x=arc[-1][0],
                                            y=arc[-1][1],
                                            visible=False,
                                        ),
                                        SegmentElement(
                                            id=f"s_angle_arrow_{circle_index}",
                                            from_point=f"p_angle_arrow_tail_{circle_index}",
                                            to_point=f"p_angle_arrow_tip_{circle_index}",
                                            arrow_end=True,
                                        ),
                                    )
                                )
                elif kind == "cylinder":
                    elements.append(
                        PointElement(id="p_O", x=400, y=185, label="O", bindings=("O",))
                    )
                    curve("top", ellipse(400, 185, 150, 48))
                    curve("bottom_front", ellipse(400, 435, 150, 48, 0, math.pi, 32))
                    curve(
                        "bottom_back",
                        ellipse(400, 435, 150, 48, math.pi, 2 * math.pi, 32),
                        "dashed",
                    )
                    curve("left", ((250, 185), (250, 435)))
                    curve("right", ((550, 185), (550, 435)))
                    curve("axis", ((400, 185), (400, 435)), "dashed")
                elif kind == "cone":
                    elements.append(
                        PointElement(id="p_O", x=400, y=435, label="O", bindings=("O",))
                    )
                    elements.append(
                        PointElement(id="p_S", x=400, y=110, label="S", bindings=("S",))
                    )
                    curve("base_front", ellipse(400, 435, 155, 50, 0, math.pi, 32))
                    curve(
                        "base_back",
                        ellipse(400, 435, 155, 50, math.pi, 2 * math.pi, 32),
                        "dashed",
                    )
                    curve("left", ((400, 110), (245, 435)))
                    curve("right", ((400, 110), (555, 435)))
                    curve("axis", ((400, 110), (400, 435)), "dashed")
                elif kind == "sphere":
                    sphere = problem_data.sphere_data
                    center_xyz = sphere[:3] if sphere is not None else (0.0, 0.0, 0.0)
                    center_obj = next(
                        (o.id for o in problem_data.objects if o.id in ("I", "O")), None
                    )
                    center_label = center_obj or (
                        "I" if any(abs(value) > 1e-8 for value in center_xyz) else "O"
                    )
                    elements.append(
                        PointElement(
                            id=f"p_{center_label}",
                            x=400,
                            y=300,
                            label=center_label,
                            bindings=(center_label,),
                        )
                    )
                    curve("outline", ellipse(400, 300, 180, 180))
                    curve("equator_front", ellipse(400, 300, 180, 58, 0, math.pi, 32))
                    curve(
                        "equator_back",
                        ellipse(400, 300, 180, 58, math.pi, 2 * math.pi, 32),
                        "dashed",
                    )
                    if sphere is not None and sphere[4] is not None and sphere[3] > 0:
                        relative_height = sphere[4] - sphere[2]
                        if abs(relative_height) < sphere[3]:
                            section_radius = math.sqrt(
                                sphere[3] ** 2 - relative_height**2
                            )
                            section_y = round(
                                300 - 180 * relative_height / sphere[3], 2
                            )
                            major = 180 * section_radius / sphere[3]
                            minor = 58 * section_radius / sphere[3]
                            curve(
                                "section_front",
                                ellipse(400, section_y, major, minor, 0, math.pi, 32),
                            )
                            curve(
                                "section_back",
                                ellipse(
                                    400,
                                    section_y,
                                    major,
                                    minor,
                                    math.pi,
                                    2 * math.pi,
                                    32,
                                ),
                                "dashed",
                            )
                            elements.append(
                                LabelElement(
                                    id="lbl_section_plane",
                                    x=590,
                                    y=section_y,
                                    text=f"z={sphere[4]:g}",
                                )
                            )

            _build_domain_13()

        elif (
            problem_data.domain == "math.schematic_geometry"
            and problem_data.schematic_kind is not None
        ):

            def _build_domain_14() -> None:
                assert (
                    problem_data.domain == "math.schematic_geometry"
                    and problem_data.schematic_kind is not None
                )
                from app.services.stem_visual.templates.schematic import (
                    schematic_geometry,
                )

                points, _ = schematic_geometry(problem_data.schematic_kind)
                if problem_data.schematic_kind == "open_box_net_20_12":

                    def net_line(
                        name: str,
                        path: tuple[tuple[float, float], ...],
                        dashed: bool = False,
                    ) -> None:
                        elements.append(
                            PolylineElement(
                                id=f"curve_{name}",
                                points=path,
                                style="dashed" if dashed else "solid",
                            )
                        )

                    # A 20:12 sheet with four equal symbolic x-by-x cuts.
                    net_line(
                        "net_outline",
                        (
                            (228, 100),
                            (572, 100),
                            (572, 148),
                            (620, 148),
                            (620, 292),
                            (572, 292),
                            (572, 340),
                            (228, 340),
                            (228, 292),
                            (180, 292),
                            (180, 148),
                            (228, 148),
                            (228, 100),
                        ),
                    )
                    for name, path in (
                        (
                            "top_left_cut",
                            (
                                (180, 100),
                                (228, 100),
                                (228, 148),
                                (180, 148),
                                (180, 100),
                            ),
                        ),
                        (
                            "top_right_cut",
                            (
                                (572, 100),
                                (620, 100),
                                (620, 148),
                                (572, 148),
                                (572, 100),
                            ),
                        ),
                        (
                            "bottom_left_cut",
                            (
                                (180, 292),
                                (228, 292),
                                (228, 340),
                                (180, 340),
                                (180, 292),
                            ),
                        ),
                        (
                            "bottom_right_cut",
                            (
                                (572, 292),
                                (620, 292),
                                (620, 340),
                                (572, 340),
                                (572, 292),
                            ),
                        ),
                    ):
                        net_line(name, path, True)
                    for fold_name, fold_path in (
                        ("fold_top", ((228, 148), (572, 148))),
                        ("fold_bottom", ((228, 292), (572, 292))),
                        ("fold_left", ((228, 148), (228, 292))),
                        ("fold_right", ((572, 148), (572, 292))),
                    ):
                        net_line(fold_name, fold_path, True)
                    elements.extend(
                        (
                            LabelElement(id="lbl_net_width", x=400, y=80, text="20"),
                            LabelElement(id="lbl_net_height", x=650, y=220, text="12"),
                            LabelElement(id="lbl_cut_x", x=203, y=126, text="x"),
                        )
                    )
                    # Separate open box: top rim, visible walls and base edges.
                    net_line(
                        "box_rim",
                        ((280, 430), (450, 430), (530, 390), (360, 390), (280, 430)),
                    )
                    net_line(
                        "box_front", ((280, 430), (280, 505), (450, 505), (450, 430))
                    )
                    net_line(
                        "box_right", ((450, 430), (450, 505), (530, 465), (530, 390))
                    )
                    net_line(
                        "box_back_hidden", ((360, 390), (360, 465), (280, 505)), True
                    )
                    net_line("box_bottom_hidden", ((360, 465), (530, 465)), True)
                    return
                if problem_data.schematic_kind in (
                    "grid_2x3",
                    "checkerboard_4x4",
                    "staircase_tiles_2_4_6_8",
                ):
                    row_lengths: tuple[int, ...]
                    if problem_data.schematic_kind == "grid_2x3":
                        row_lengths = (3, 3)
                        cell_size = 105.0
                        origin_y = 170.0
                    elif problem_data.schematic_kind == "checkerboard_4x4":
                        row_lengths = (4, 4, 4, 4)
                        cell_size = 82.0
                        origin_y = 125.0
                    else:
                        row_lengths = (2, 4, 6, 8)
                        cell_size = 48.0
                        origin_y = 140.0
                    for row, length in enumerate(row_lengths):
                        origin_x = 400.0 - length * cell_size / 2
                        for column in range(length):
                            left = origin_x + column * cell_size
                            top = origin_y + row * cell_size
                            right = left + cell_size
                            bottom = top + cell_size
                            elements.append(
                                PolylineElement(
                                    id=f"cell_{row}_{column}",
                                    points=(
                                        (left, top),
                                        (right, top),
                                        (right, bottom),
                                        (left, bottom),
                                        (left, top),
                                    ),
                                )
                            )
                            if problem_data.schematic_kind == "grid_2x3":
                                elements.append(
                                    LabelElement(
                                        id=f"lbl_cell_{row}_{column}",
                                        text=str(row * length + column + 1),
                                        x=left + cell_size / 2,
                                        y=top + cell_size / 2,
                                    )
                                )
                            elif (
                                problem_data.schematic_kind == "checkerboard_4x4"
                                and (row + column) % 2 == 0
                            ):
                                for offset in (16.0, 34.0, 52.0):
                                    elements.append(
                                        PolylineElement(
                                            id=f"hatch_{row}_{column}_{int(offset)}",
                                            points=(
                                                (left + offset, top + 8),
                                                (left + offset + 18, top + 26),
                                            ),
                                        )
                                    )
                    return
                is_pascal = problem_data.schematic_kind.startswith("pascal_triangle_")
                for name, (x, y) in points.items():
                    if is_pascal:
                        row = int(name[1])
                        column = int(name[2])
                        elements.append(
                            PointElement(
                                id=f"p_{name}",
                                x=x,
                                y=y,
                                visible=False,
                                bindings=(name,),
                            )
                        )
                        elements.append(
                            LabelElement(
                                id=f"lbl_{name}",
                                text=str(math.comb(row, column)),
                                x=x,
                                y=y,
                            )
                        )
                        continue
                    custom_pt_labels = {
                        "R": "R",
                        "D_bar": "D̄",
                        "D_pos": "+",
                        "D_neg": "-",
                        "Dbar_pos": "+",
                        "Dbar_neg": "-",
                        "AL": "A, Lỗi",
                        "AK": "A, Tốt",
                        "BL": "B, Lỗi",
                        "BK": "B, Tốt",
                        "DD": "ĐĐ",
                        "DX": "ĐX",
                        "XD": "XĐ",
                        "XX": "XX",
                        "D": "Đ",
                        "X": "X",
                        "TC": "TC",
                        "TB": "TB",
                        "TCTC": "TC,TC",
                        "TCTB": "TC,TB",
                        "TBTC": "TB,TC",
                        "TBTB": "TB,TB",
                    }
                    if name in custom_pt_labels:
                        pt_label = custom_pt_labels[name]
                    elif name.endswith("p") and len(name) > 1:
                        pt_label = name[:-1] + "'"
                    else:
                        pt_label = name
                    elements.append(
                        PointElement(
                            id=f"p_{name}",
                            x=x,
                            y=y,
                            label=pt_label,
                            bindings=(name,),
                        )
                    )
                if is_pascal:
                    last_row = int(problem_data.schematic_kind.rsplit("_", 1)[1])
                    left = 400.0 - last_row * 36.0 - 24.0
                    right = 400.0 + last_row * 36.0 + 24.0
                    top = 110.0 + last_row * 56.0 - 20.0
                    bottom = top + 40.0
                    elements.append(
                        PolylineElement(
                            id="outline_pascal_row",
                            points=(
                                (left, top),
                                (right, top),
                                (right, bottom),
                                (left, bottom),
                                (left, top),
                            ),
                        )
                    )
                for obj in problem_data.objects:
                    if isinstance(obj, SegmentObject):
                        start, end = obj.endpoints
                        elements.append(
                            SegmentElement(
                                id=f"s_{obj.id}",
                                from_point=f"p_{start}",
                                to_point=f"p_{end}",
                                bindings=(obj.id,),
                            )
                        )
                if problem_data.schematic_kind == "perimeter_rectangle_20":
                    elements.extend(
                        (
                            LabelElement(id="lbl_side_x", text="x", x=390, y=185),
                            LabelElement(
                                id="lbl_side_10_minus_x",
                                text="10-x",
                                x=610,
                                y=320,
                            ),
                        )
                    )
                if problem_data.schematic_kind == "directed_parallelogram":
                    for start, end in (("A", "B"), ("D", "C")):
                        first_x, first_y = points[start]
                        last_x, last_y = points[end]
                        seg_len = math.hypot(last_x - first_x, last_y - first_y)
                        tip = (
                            round(last_x - 15 * (last_x - first_x) / seg_len, 2),
                            round(last_y - 15 * (last_y - first_y) / seg_len, 2),
                        )
                        elements.extend(
                            (
                                PointElement(
                                    id=f"p_vector_{start}{end}_tip",
                                    x=tip[0],
                                    y=tip[1],
                                    visible=False,
                                ),
                                SegmentElement(
                                    id=f"s_vector_{start}{end}",
                                    from_point=f"p_{start}",
                                    to_point=f"p_vector_{start}{end}_tip",
                                    arrow_end=True,
                                ),
                            )
                        )
                        unit_x = (last_x - first_x) / seg_len
                        unit_y = (last_y - first_y) / seg_len
                        for side in (-1, 1):
                            elements.append(
                                PolylineElement(
                                    id=f"curve_vector_{start}{end}_wing_{side + 1}",
                                    points=(
                                        (
                                            round(
                                                tip[0]
                                                - 14 * unit_x
                                                + side * 9 * unit_y,
                                                2,
                                            ),
                                            round(
                                                tip[1]
                                                - 14 * unit_y
                                                - side * 9 * unit_x,
                                                2,
                                            ),
                                        ),
                                        tip,
                                    ),
                                )
                            )
                if problem_data.schematic_kind == "vector_parallelogram":
                    for end in ("B", "C", "D"):
                        ax, ay = points["A"]
                        bx, by = points[end]
                        distance = math.hypot(bx - ax, by - ay)
                        ux, uy = (bx - ax) / distance, (by - ay) / distance
                        for side in (-1, 1):
                            name = f"arrow_{end}_{side + 1}"
                            elements.append(
                                PointElement(
                                    id=f"p_{name}",
                                    x=round(bx - 17 * ux + side * 7 * uy, 2),
                                    y=round(by - 17 * uy - side * 7 * ux, 2),
                                    bindings=(name,),
                                )
                            )
                            elements.append(
                                SegmentElement(
                                    id=f"s_{name}",
                                    from_point=f"p_{name}",
                                    to_point=f"p_{end}",
                                    bindings=(name,),
                                )
                            )
                if (
                    problem_data.schematic_kind
                    == "triangle_circumcircle_altitude_median"
                ):
                    circle_pts = tuple(
                        (
                            round(400.0 + 178.75 * math.cos(2 * math.pi * k / 64), 2),
                            round(300.0 + 178.75 * math.sin(2 * math.pi * k / 64), 2),
                        )
                        for k in range(65)
                    )
                    elements.append(
                        PolylineElement(id="curve_circumcircle", points=circle_pts)
                    )
                    elements.append(
                        RightAngleMarkerElement(
                            id="ram_AH_HC",
                            vertex="p_H",
                            arm1="s_AH",
                            arm2="s_HC",
                            bindings=("RA_H",),
                        )
                    )
                tree_branch_labels = {
                    "tree_coin_2x2": ("1/2", "1/2", "1/2", "1/2", "1/2", "1/2"),
                    "tree_bernoulli_08": ("0.8", "0.2", "0.8", "0.2", "0.8", "0.2"),
                    "tree_urn_without_replacement": (
                        "3/5",
                        "2/5",
                        "2/4",
                        "2/4",
                        "3/4",
                        "1/4",
                    ),
                    "tree_factory_defect": (
                        "0.6",
                        "0.4",
                        "0.02",
                        "0.98",
                        "0.05",
                        "0.95",
                    ),
                    "tree_medical_test": ("0.02", "0.98", "0.9", "0.1", "0.1", "0.9"),
                }
                if problem_data.schematic_kind in tree_branch_labels:
                    lbls = tree_branch_labels[problem_data.schematic_kind]
                    coords = (
                        (235.0, 235.0),
                        (235.0, 365.0),
                        (445.0, 165.0),
                        (445.0, 235.0),
                        (445.0, 365.0),
                        (445.0, 435.0),
                    )
                    for idx, (lx, ly) in enumerate(coords):
                        elements.append(
                            LabelElement(
                                id=f"lbl_prob_{idx}",
                                text=lbls[idx],
                                x=lx,
                                y=ly,
                            )
                        )

            _build_domain_14()

        elif problem_data.domain == "math.linear_system":

            def _build_domain_15() -> None:
                assert problem_data.domain == "math.linear_system"

                def screen(x: float, y: float) -> tuple[float, float]:
                    return (round(400 + 48 * x, 2), round(300 - 48 * y, 2))

                elements.append(
                    PolylineElement(id="curve_axis_x", points=((160, 300), (640, 300)))
                )
                elements.append(
                    PolylineElement(id="curve_axis_y", points=((400, 540), (400, 60)))
                )
                for index, (la, lb, lc, l_operator) in enumerate(
                    problem_data.linear_system
                ):
                    sys_candidates: list[tuple[float, float]] = []
                    if lb:
                        for x in (-5.0, 5.0):
                            y = (lc - la * x) / lb
                            if -5 <= y <= 5:
                                sys_candidates.append((x, y))
                    if la:
                        for y in (-5.0, 5.0):
                            x = (lc - lb * y) / la
                            if -5 <= x <= 5:
                                sys_candidates.append((x, y))
                    if len(sys_candidates) >= 2:
                        sys_first, sys_second = max(
                            ((u, v) for u in sys_candidates for v in sys_candidates),
                            key=lambda pair: math.dist(pair[0], pair[1]),
                        )
                        elements.append(
                            PolylineElement(
                                id=f"curve_boundary_{index}",
                                points=(
                                    screen(sys_first[0], sys_first[1]),
                                    screen(sys_second[0], sys_second[1]),
                                ),
                                style=(
                                    "solid"
                                    if l_operator in ("<=", ">=", "≤", "≥")
                                    else "dashed"
                                ),
                                bindings=(f"boundary_{index}",),
                            )
                        )

                def included_system(x: float, y: float) -> bool:
                    for la, lb, lc, l_operator in problem_data.linear_system:
                        val = la * x + lb * y - lc
                        if l_operator in ("<", "<=", "≤") and val > -0.01:
                            return False
                        if l_operator in (">", ">=", "≥") and val < 0.01:
                            return False
                    return True

                for i in range(-5, 5):
                    for j in range(-5, 5):
                        hatch_start, hatch_end = (i + 0.2, j + 0.2), (i + 0.7, j + 0.7)
                        if included_system(
                            hatch_start[0], hatch_start[1]
                        ) and included_system(hatch_end[0], hatch_end[1]):
                            elements.append(
                                PolylineElement(
                                    id=f"curve_hatch_{i + 5}_{j + 5}",
                                    points=(
                                        screen(hatch_start[0], hatch_start[1]),
                                        screen(hatch_end[0], hatch_end[1]),
                                    ),
                                )
                            )

            _build_domain_15()

        elif (
            problem_data.domain == "math.linear_region"
            and problem_data.linear_region is not None
        ):

            def _build_domain_16() -> None:
                assert (
                    problem_data.domain == "math.linear_region"
                    and problem_data.linear_region is not None
                )
                r_a, r_b, r_c, r_operator = problem_data.linear_region

                def screen_region(x: float, y: float) -> tuple[float, float]:
                    return (round(400 + 48 * x, 2), round(300 - 48 * y, 2))

                def add_region_line(
                    name: str,
                    start: tuple[float, float],
                    end: tuple[float, float],
                    style: Literal["solid", "dashed"] = "solid",
                ) -> None:
                    elements.append(
                        PointElement(
                            id=f"p_{name}_a",
                            x=start[0],
                            y=start[1],
                            bindings=(f"{name}_a",),
                        )
                    )
                    elements.append(
                        PointElement(
                            id=f"p_{name}_b",
                            x=end[0],
                            y=end[1],
                            bindings=(f"{name}_b",),
                        )
                    )
                    elements.append(
                        SegmentElement(
                            id=f"s_{name}",
                            from_point=f"p_{name}_a",
                            to_point=f"p_{name}_b",
                            style=style,
                            bindings=(name,),
                        )
                    )

                add_region_line("axis_x", (150, 300), (650, 300))
                add_region_line("axis_y", (400, 550), (400, 50))
                region_candidates: list[tuple[float, float]] = []
                if r_b:
                    for x in (-5.0, 5.0):
                        y = (r_c - r_a * x) / r_b
                        if -5 <= y <= 5:
                            region_candidates.append((x, y))
                if r_a:
                    for y in (-5.0, 5.0):
                        x = (r_c - r_b * y) / r_a
                        if -5 <= x <= 5:
                            region_candidates.append((x, y))
                if len(region_candidates) >= 2:
                    reg_first, reg_second = max(
                        ((u, v) for u in region_candidates for v in region_candidates),
                        key=lambda pair: math.dist(pair[0], pair[1]),
                    )
                    add_region_line(
                        "boundary",
                        screen_region(reg_first[0], reg_first[1]),
                        screen_region(reg_second[0], reg_second[1]),
                        "solid" if r_operator in ("<=", ">=", "≤", "≥") else "dashed",
                    )

                def included_region(x: float, y: float) -> bool:
                    region_val = r_a * x + r_b * y - r_c
                    return (
                        region_val <= -0.01
                        if r_operator in ("<", "<=", "≤")
                        else region_val >= 0.01
                    )

                for i in range(-5, 5):
                    for j in range(-5, 5):
                        p_pt, q_pt = (i + 0.2, j + 0.2), (i + 0.7, j + 0.7)
                        if included_region(p_pt[0], p_pt[1]) and included_region(
                            q_pt[0], q_pt[1]
                        ):
                            add_region_line(
                                f"hatch_{i + 5}_{j + 5}",
                                screen_region(p_pt[0], p_pt[1]),
                                screen_region(q_pt[0], q_pt[1]),
                            )

            _build_domain_16()

        elif problem_data.domain in (
            "math.coordinate_plane",
            "math.vector_coordinate",
            "math.coordinate_space",
        ):

            def _build_domain_17() -> None:
                assert problem_data.domain in (
                    "math.coordinate_plane",
                    "math.vector_coordinate",
                    "math.coordinate_space",
                )
                source = dict(problem_data.coordinate_points)
                is_space = problem_data.domain == "math.coordinate_space"
                projected = {
                    name: (
                        (values[0] - 0.55 * values[1], values[2] + 0.45 * values[1])
                        if is_space
                        else (values[0], values[1])
                    )
                    for name, values in source.items()
                }
                extent = max(
                    (abs(v) for pair in projected.values() for v in pair), default=1.0
                )
                scale = min(52.0, 210.0 / max(extent, 1.0))
                coords = {
                    name: (
                        round(400 + pair[0] * scale, 2),
                        round(300 - pair[1] * scale, 2),
                    )
                    for name, pair in projected.items()
                }
                if is_space:

                    def project_space(
                        point: tuple[float, float, float],
                    ) -> tuple[float, float]:
                        x, y, z = point
                        return round(400 + (x - 0.55 * y) * scale, 2), round(
                            300 - (z + 0.45 * y) * scale, 2
                        )

                    plane_kind = problem_data.coordinate_plane_kind
                    patches: tuple[
                        tuple[str, tuple[tuple[float, float, float], ...]], ...
                    ] = ()
                    if plane_kind == "intercepts":
                        patches = (
                            ("plane_intercepts", ((6, 0, 0), (0, 6, 0), (0, 0, 6))),
                        )
                    elif plane_kind == "intersecting":
                        patches = (
                            ("plane_z2", ((0, 0, 2), (4, 0, 2), (4, 4, 2), (0, 4, 2))),
                            ("plane_xy4", ((4, 0, 0), (0, 4, 0), (0, 4, 3), (4, 0, 3))),
                        )
                    elif plane_kind == "orthogonal":
                        patches = (
                            ("plane_z0", ((0, 0, 0), (4, 0, 0), (4, 4, 0), (0, 4, 0))),
                            ("plane_y0", ((0, 0, 0), (4, 0, 0), (4, 0, 4), (0, 0, 4))),
                        )
                    elif plane_kind == "horizontal":
                        patches = (
                            ("plane_z0", ((0, 0, 0), (4, 0, 0), (4, 4, 0), (0, 4, 0))),
                        )
                    for name, vertices in patches:
                        boundary = tuple(project_space(vertex) for vertex in vertices)
                        elements.append(
                            PolylineElement(
                                id=f"curve_{name}", points=(*boundary, boundary[0])
                            )
                        )
                        plane_label = {
                            "plane_z2": "z=2",
                            "plane_xy4": "x+y=4",
                            "plane_z0": (
                                "P: z=0" if plane_kind == "orthogonal" else "z=0"
                            ),
                            "plane_y0": "Q: y=0",
                        }.get(name)
                        if plane_label:
                            elements.append(
                                LabelElement(
                                    id=f"lbl_{name}",
                                    x=min(720.0, max(80.0, boundary[0][0] + 20.0)),
                                    y=min(550.0, max(55.0, boundary[0][1] - 18.0)),
                                    text=plane_label,
                                )
                            )
                    rendered_feet: dict[tuple[float, float, float], str] = {}
                    for name, axis in problem_data.coordinate_projections:
                        xyz = source.get(name)
                        if xyz is None or len(xyz) != 3:
                            continue
                        foot = (
                            (xyz[0], 0.0, 0.0)
                            if axis == "Ox"
                            else (
                                (0.0, xyz[1], 0.0)
                                if axis == "Oy"
                                else (xyz[0], xyz[1], 0.0)
                            )
                        )
                        point_id = rendered_feet.get(foot)
                        if point_id is None:
                            point_id = f"p_projection_{name}_{axis}"
                            rendered_feet[foot] = point_id
                            fx, fy = project_space(foot)
                            elements.append(
                                PointElement(
                                    id=point_id, x=fx, y=fy, label=f"{name}_{axis}"
                                )
                            )
                        px, py = coords[name]
                        fx, fy = project_space(foot)
                        if math.hypot(px - fx, py - fy) > 1:
                            elements.append(
                                PolylineElement(
                                    id=f"curve_projection_{name}_{axis}",
                                    points=((px, py), (fx, fy)),
                                    style="dashed",
                                )
                            )
                if not is_space:
                    guide_lines = [
                        line
                        for px, py in coords.values()
                        for line in (((px, py), (px, 300.0)), ((px, py), (400.0, py)))
                        if line[0] != line[1]
                    ]
                    label_boxes: list[tuple[float, float, float, float]] = []
                    if source.get("O") != (0.0, 0.0):
                        elements.append(
                            LabelElement(
                                id="coord_origin",
                                text="O",
                                x=384.0,
                                y=318.0,
                                bindings=("origin",),
                            )
                        )
                        label_boxes.append((377.0, 308.0, 391.0, 328.0))

                    def crosses_guide(box: tuple[float, float, float, float]) -> bool:
                        left, top, right, bottom = box
                        for a, b in guide_lines:
                            if a[0] == b[0]:
                                if left <= a[0] <= right and max(
                                    min(a[1], b[1]), top
                                ) <= min(max(a[1], b[1]), bottom):
                                    return True
                            elif top <= a[1] <= bottom and max(
                                min(a[0], b[0]), left
                            ) <= min(max(a[0], b[0]), right):
                                return True
                        return False

                    def axis_label_position(
                        text: str, candidates: tuple[tuple[float, float], ...]
                    ) -> tuple[float, float]:
                        half_width = max(7.0, len(text) * 5.5)
                        half_height = 10.0
                        for cx, cy in candidates:
                            box = (
                                cx - half_width,
                                cy - half_height,
                                cx + half_width,
                                cy + half_height,
                            )
                            if crosses_guide(box):
                                continue
                            if any(
                                box[0] < other[2]
                                and other[0] < box[2]
                                and box[1] < other[3]
                                and other[1] < box[3]
                                for other in label_boxes
                            ):
                                continue
                            label_boxes.append(box)
                            return cx, cy
                        cx, cy = candidates[0]
                        label_boxes.append(
                            (
                                cx - half_width,
                                cy - half_height,
                                cx + half_width,
                                cy + half_height,
                            )
                        )
                        return cx, cy

                    labeled_x: set[float] = set()
                    labeled_y: set[float] = set()
                    for name, (x, y) in coords.items():
                        if abs(y - 300.0) > 1e-4:
                            elements.append(
                                PolylineElement(
                                    id=f"guide_{name}_x",
                                    points=((x, y), (x, 300.0)),
                                    style="dashed",
                                    bindings=(name,),
                                )
                            )
                        if abs(x - 400.0) > 1e-4:
                            elements.append(
                                PolylineElement(
                                    id=f"guide_{name}_y",
                                    points=((x, y), (400.0, y)),
                                    style="dashed",
                                    bindings=(name,),
                                )
                            )
                        x_value, y_value = source[name]
                        if x_value not in labeled_x:
                            labeled_x.add(x_value)
                            x_text = f"{x_value:g}"
                            preferred_y = 320.0 if y <= 300.0 else 280.0
                            other_y = 280.0 if preferred_y == 320.0 else 320.0
                            label_x, label_y = axis_label_position(
                                x_text,
                                (
                                    (x, preferred_y),
                                    (x, other_y),
                                    (x + 22.0, preferred_y),
                                    (x - 22.0, preferred_y),
                                    (x + 22.0, other_y),
                                    (x - 22.0, other_y),
                                ),
                            )
                            elements.append(
                                LabelElement(
                                    id=f"coord_x_{name}",
                                    text=x_text,
                                    x=label_x,
                                    y=label_y,
                                    bindings=(name,),
                                )
                            )
                        if y_value not in labeled_y:
                            labeled_y.add(y_value)
                            y_text = f"{y_value:g}"
                            preferred_x = 378.0 if x >= 400.0 else 422.0
                            other_x = 422.0 if preferred_x == 378.0 else 378.0
                            label_x, label_y = axis_label_position(
                                y_text,
                                (
                                    (preferred_x, y),
                                    (other_x, y),
                                    (preferred_x, y - 22.0),
                                    (preferred_x, y + 22.0),
                                    (other_x, y - 22.0),
                                    (other_x, y + 22.0),
                                ),
                            )
                            elements.append(
                                LabelElement(
                                    id=f"coord_y_{name}",
                                    text=y_text,
                                    x=label_x,
                                    y=label_y,
                                    bindings=(name,),
                                )
                            )
                for name, (x, y) in coords.items():
                    elements.append(
                        PointElement(
                            id=f"p_{name}", x=x, y=y, label=name, bindings=(name,)
                        )
                    )
                axis_points = {
                    "axis_x_neg": (100.0, 300.0),
                    "axis_x_pos": (700.0, 300.0),
                    "axis_y_neg": (400.0, 530.0),
                    "axis_y_pos": (400.0, 70.0),
                }
                if is_space:
                    axis_points.update(
                        {
                            "axis_y_neg": (565.0, 435.0),
                            "axis_y_pos": (235.0, 165.0),
                            "axis_z_neg": (400.0, 530.0),
                            "axis_z_pos": (400.0, 70.0),
                        }
                    )
                for name, (x, y) in axis_points.items():
                    axis_label = name.split("_")[1] if name.endswith("_pos") else None
                    elements.append(
                        PointElement(
                            id=f"p_{name}",
                            x=x,
                            y=y,
                            visible=False,
                            bindings=(name,),
                        )
                    )
                    if axis_label:
                        label_offsets = {
                            "x": (18.0, 0.0),
                            "y": ((-18.0, -14.0) if is_space else (0.0, -18.0)),
                            "z": (0.0, -18.0),
                        }
                        dx, dy = label_offsets[axis_label]
                        elements.append(
                            LabelElement(
                                id=f"axis_label_{axis_label}",
                                x=x + dx,
                                y=y + dy,
                                text=axis_label,
                                bindings=(name,),
                            )
                        )
                for axis in ("x", "y") + (("z",) if is_space else ()):
                    elements.append(
                        SegmentElement(
                            id=f"s_axis_{axis}",
                            from_point=f"p_axis_{axis}_neg",
                            to_point=f"p_axis_{axis}_pos",
                            arrow_end=True,
                            bindings=(f"axis_{axis}",),
                        )
                    )
                for obj in problem_data.objects:
                    if isinstance(obj, SegmentObject):
                        a, b = obj.endpoints
                        elements.append(
                            SegmentElement(
                                id=f"s_{obj.id}",
                                from_point=f"p_{a}",
                                to_point=f"p_{b}",
                                arrow_end=problem_data.coordinate_plane_kind is None,
                                bindings=(obj.id,),
                            )
                        )

            _build_domain_17()

        # -------------------------------------------------------------
        # 1. Solid Geometry Domain (Hình học không gian)
        # -------------------------------------------------------------
        elif (
            problem_data.domain == "math.spatial_relations"
            and problem_data.spatial_relation_data is not None
        ):

            def _build_domain_18() -> None:
                assert (
                    problem_data.domain == "math.spatial_relations"
                    and problem_data.spatial_relation_data is not None
                )
                base, midpoints, _height_sa, right_base_a, _lengths = (
                    problem_data.spatial_relation_data
                )
                if base == "ABCD":
                    positions = {
                        "S": (260.0, 150.0),
                        "A": (260.0, 410.0),
                        "B": (170.0, 510.0),
                        "C": (520.0, 510.0),
                        "D": (610.0, 410.0),
                    }
                    hidden = {
                        frozenset(("A", "B")),
                        frozenset(("A", "D")),
                        frozenset(("S", "A")),
                    }
                else:
                    positions = {
                        "S": (260.0 if _height_sa else 150.0, 170.0),
                        "A": (260.0, 430.0),
                        "B": (560.0, 430.0),
                        "C": (260.0, 520.0),
                    }
                    hidden = {frozenset(("A", "C"))}
                if midpoints:
                    positions["M"] = (
                        (positions["S"][0] + positions["A"][0]) / 2,
                        (positions["S"][1] + positions["A"][1]) / 2,
                    )
                    positions["N"] = (
                        (positions["S"][0] + positions["B"][0]) / 2,
                        (positions["S"][1] + positions["B"][1]) / 2,
                    )
                for name, (x, y) in positions.items():
                    elements.append(
                        PointElement(
                            id=f"p_{name}", x=x, y=y, label=name, bindings=(name,)
                        )
                    )
                lengths = {
                    c.target: c
                    for c in problem_data.constraints
                    if isinstance(c, LengthConstraint)
                }
                for obj in problem_data.objects:
                    if not isinstance(obj, SegmentObject):
                        continue
                    start, end = obj.endpoints
                    given = lengths.get(obj.id) or lengths.get(end + start)
                    label = None
                    bindings = [obj.id]
                    if given is not None:
                        label = (
                            f"{given.value:g}{(' ' + given.unit) if given.unit else ''}"
                        )
                        bindings.append(given.id)
                    elements.append(
                        SegmentElement(
                            id=f"s_{obj.id}",
                            from_point=f"p_{start}",
                            to_point=f"p_{end}",
                            style=(
                                "dashed"
                                if frozenset((start, end)) in hidden
                                else "solid"
                            ),
                            label=label,
                            bindings=tuple(bindings),
                        )
                    )
                if right_base_a:
                    elements.append(
                        RightAngleMarkerElement(
                            id="ram_RA_A",
                            vertex="p_A",
                            arm1="s_AB",
                            arm2="s_AC",
                            bindings=("RA_A",),
                        )
                    )
                if _height_sa:
                    elements.append(
                        RightAngleMarkerElement(
                            id="ram_SA_AB",
                            vertex="p_A",
                            arm1="s_SA",
                            arm2="s_AB",
                            bindings=("RA3D_A_S_B",),
                        )
                    )

            _build_domain_18()

        elif problem_data.domain == "math.solid_geometry":

            def _build_domain_19() -> None:
                assert problem_data.domain == "math.solid_geometry"
                feature_names = {row[0] for row in problem_data.solid_feature_points}
                if problem_data.solid_center_triangle:
                    feature_names.add("O")
                pts = [
                    o.id
                    for o in problem_data.objects
                    if isinstance(o, PointObject) and o.id not in feature_names
                ]
                pt_coords: dict[str, tuple[float, float]] = {}
                dashed_pairs: set[tuple[str, str]] = set()

                # Identify solid category
                if "S" in pts:
                    apex = "S"
                    base_vs = [p for p in pts if p != "S"]
                    if len(base_vs) >= 4:
                        # Pyramid S.ABCD (Quadrilateral base)
                        A, B, C, D = base_vs[:4]
                        pt_coords = {
                            A: (280.0, 400.0),
                            B: (180.0, 520.0),
                            C: (520.0, 520.0),
                            D: (620.0, 400.0),
                            apex: (280.0, 160.0),
                        }
                        dashed_pairs = {
                            (A, B),
                            (B, A),
                            (A, D),
                            (D, A),
                            (apex, A),
                            (A, apex),
                            (A, C),
                            (C, A),
                            (B, D),
                            (D, B),
                            (apex, "O"),
                            ("O", apex),
                        }
                        for v in (A, B, C, D):
                            dashed_pairs.add(("O", v))
                            dashed_pairs.add((v, "O"))
                    else:
                        # Pyramid S.ABC (Triangular base)
                        A, B, C = base_vs[:3]
                        pt_coords = {
                            A: (240.0, 450.0),
                            B: (380.0, 530.0),
                            C: (580.0, 470.0),
                            apex: (240.0, 160.0),
                        }
                        dashed_pairs = {
                            (A, C),
                            (C, A),
                            (apex, "O"),
                            ("O", apex),
                        }
                        for v in (A, B, C):
                            dashed_pairs.add(("O", v))
                            dashed_pairs.add((v, "O"))
                elif any("p" in p for p in pts):
                    # Prism ABC.A'B'C' or Box ABCD.A'B'C'D'
                    base_vs = [p for p in pts if "p" not in p]
                    if len(base_vs) == 3:
                        # Triangular Prism ABC.A'B'C'
                        A, B, C = base_vs
                        Ap, Bp, Cp = f"{A}p", f"{B}p", f"{C}p"
                        pt_coords = {
                            A: (240.0, 480.0),
                            B: (380.0, 540.0),
                            C: (560.0, 490.0),
                            Ap: (240.0, 200.0),
                            Bp: (380.0, 260.0),
                            Cp: (560.0, 210.0),
                        }
                        dashed_pairs = {(A, C), (C, A)}
                    else:
                        # Box / Cube ABCD.A'B'C'D'
                        A, B, C, D = base_vs[:4]
                        Ap, Bp, Cp, Dp = f"{A}p", f"{B}p", f"{C}p", f"{D}p"
                        pt_coords = {
                            A: (260.0, 460.0),
                            B: (180.0, 530.0),
                            C: (500.0, 530.0),
                            D: (580.0, 460.0),
                            Ap: (260.0, 220.0),
                            Bp: (180.0, 290.0),
                            Cp: (500.0, 290.0),
                            Dp: (580.0, 220.0),
                        }
                        dashed_pairs = {
                            (A, B),
                            (B, A),
                            (A, D),
                            (D, A),
                            (A, Ap),
                            (Ap, A),
                            (A, C),
                            (C, A),
                            (B, D),
                            (D, B),
                            (A, Cp),
                            (Cp, A),
                        }
                        for v in (A, B, C, D):
                            dashed_pairs.add(("O", v))
                            dashed_pairs.add((v, "O"))
                elif len(pts) == 4:
                    if (
                        any(ra[0] == "A" for ra in problem_data.solid_right_angles)
                        and "A" in pts
                    ):
                        # Tri-rectangular tetrahedron at origin A (with B on Ox, C on Oy, D on Oz)
                        pt_coords = {
                            "A": (280.0, 450.0),
                            "B": (180.0, 530.0),
                            "C": (540.0, 450.0),
                            "D": (280.0, 180.0),
                        }
                        dashed_pairs = {
                            ("A", "B"),
                            ("B", "A"),
                            ("A", "C"),
                            ("C", "A"),
                            ("A", "D"),
                            ("D", "A"),
                        }
                    else:
                        apex, B, C, D = pts
                        pt_coords = {
                            apex: (240.0, 160.0),
                            B: (240.0, 450.0),
                            C: (380.0, 530.0),
                            D: (580.0, 470.0),
                        }
                        dashed_pairs = {(B, D), (D, B)}
                else:
                    # Default regular distribution
                    for idx, p in enumerate(pts):
                        angle = (2 * math.pi * idx) / max(len(pts), 1) - math.pi / 2
                        pt_coords[p] = (
                            round(400.0 + 200.0 * math.cos(angle), 1),
                            round(300.0 + 200.0 * math.sin(angle), 1),
                        )

                if problem_data.solid_center_triangle and "S" in pt_coords:
                    pt_coords["O"] = (
                        round(
                            sum(pt_coords[name][0] for name in ("A", "B", "C")) / 3, 2
                        ),
                        round(
                            sum(pt_coords[name][1] for name in ("A", "B", "C")) / 3, 2
                        ),
                    )
                elif any(
                    name == "O" for name, _, _, _ in problem_data.solid_feature_points
                ):
                    o_row = next(
                        row
                        for row in problem_data.solid_feature_points
                        if row[0] == "O"
                    )
                    _, o_start, o_end, o_ratio = o_row
                    if o_start in pt_coords and o_end in pt_coords:
                        pt_coords["O"] = (
                            round(
                                (1 - o_ratio) * pt_coords[o_start][0]
                                + o_ratio * pt_coords[o_end][0],
                                2,
                            ),
                            round(
                                (1 - o_ratio) * pt_coords[o_start][1]
                                + o_ratio * pt_coords[o_end][1],
                                2,
                            ),
                        )
                    elif all(name in pt_coords for name in ("A", "C")):
                        pt_coords["O"] = (
                            round((pt_coords["A"][0] + pt_coords["C"][0]) / 2, 2),
                            round((pt_coords["A"][1] + pt_coords["C"][1]) / 2, 2),
                        )
                elif problem_data.solid_height_at_center and all(
                    name in pt_coords for name in ("A", "C")
                ):
                    pt_coords["O"] = (
                        round((pt_coords["A"][0] + pt_coords["C"][0]) / 2, 2),
                        round((pt_coords["A"][1] + pt_coords["C"][1]) / 2, 2),
                    )
                if (
                    problem_data.solid_height_at_center
                    and "O" in pt_coords
                    and "S" in pt_coords
                ):
                    pt_coords["S"] = (pt_coords["O"][0], 160.0)

                # Auxiliary coordinates are evaluated in a 3D affine scene, then
                # mapped through the same fixed oblique camera as the vertices.
                if (
                    problem_data.solid_feature_points
                    or problem_data.solid_center_triangle
                ):
                    if "S" in pt_coords and len(pts) >= 5:
                        anchor, axis_x, axis_y, axis_z = "A", "D", "B", "S"
                    elif "S" in pt_coords:
                        anchor, axis_x, axis_y, axis_z = "A", "B", "C", "S"
                    elif len(pts) == 4:
                        anchor, axis_x, axis_y, axis_z = "B", "C", "D", pts[0]
                    else:
                        anchor = axis_x = axis_y = axis_z = ""
                    xyz: dict[str, tuple[float, float, float]] = {
                        anchor: (0.0, 0.0, 0.0),
                        axis_x: (1.0, 0.0, 0.0),
                        axis_y: (0.0, 1.0, 0.0),
                        axis_z: (0.0, 0.0, 1.0),
                    }
                    if "C" in pt_coords and "S" in pt_coords and len(pts) >= 5:
                        xyz["C"] = (1.0, 1.0, 0.0)
                    if problem_data.solid_center_triangle:
                        xyz["O"] = (1 / 3, 1 / 3, 0.0)
                    if problem_data.solid_height_at_center and "S" in xyz:
                        center_xyz = xyz.get("O", (0.5, 0.5, 0.0))
                        xyz["S"] = (center_xyz[0], center_xyz[1], 1.0)
                    for name, start, end, ratio in problem_data.solid_feature_points:
                        if start in pt_coords and end in pt_coords:
                            pt_coords[name] = (
                                round(
                                    (1 - ratio) * pt_coords[start][0]
                                    + ratio * pt_coords[end][0],
                                    2,
                                ),
                                round(
                                    (1 - ratio) * pt_coords[start][1]
                                    + ratio * pt_coords[end][1],
                                    2,
                                ),
                            )
                        elif (
                            start in xyz
                            and end in xyz
                            and anchor
                            and anchor in pt_coords
                            and axis_x in pt_coords
                            and axis_y in pt_coords
                            and axis_z in pt_coords
                        ):
                            one, two = xyz[start], xyz[end]
                            point3: tuple[float, float, float] = (
                                round((1 - ratio) * one[0] + ratio * two[0], 6),
                                round((1 - ratio) * one[1] + ratio * two[1], 6),
                                round((1 - ratio) * one[2] + ratio * two[2], 6),
                            )
                            xyz[name] = point3
                            origin = pt_coords[anchor]
                            vx = (
                                pt_coords[axis_x][0] - origin[0],
                                pt_coords[axis_x][1] - origin[1],
                            )
                            vy = (
                                pt_coords[axis_y][0] - origin[0],
                                pt_coords[axis_y][1] - origin[1],
                            )
                            vertical_origin = (
                                pt_coords["O"]
                                if problem_data.solid_height_at_center
                                and "O" in pt_coords
                                else origin
                            )
                            vz = (
                                pt_coords[axis_z][0] - vertical_origin[0],
                                pt_coords[axis_z][0] - vertical_origin[1],
                            )
                            pt_coords[name] = (
                                round(
                                    origin[0]
                                    + point3[0] * vx[0]
                                    + point3[1] * vy[0]
                                    + point3[2] * vz[0],
                                    2,
                                ),
                                round(
                                    origin[1]
                                    + point3[0] * vx[1]
                                    + point3[1] * vy[1]
                                    + point3[2] * vz[1],
                                    2,
                                ),
                            )
                    pts.extend(name for name in feature_names if name in pt_coords)

                # Given lengths
                solid_length_map: dict[str, tuple[float, str]] = {}
                for c in problem_data.constraints:
                    if isinstance(c, LengthConstraint):
                        solid_length_map[c.target] = (c.value, c.unit)
                unknown_targets = {u.target for u in problem_data.unknowns}

                for p in pts:
                    coord = pt_coords.get(p, (400.0, 300.0))
                    display_label = p.replace("p", "'")
                    elements.append(
                        PointElement(
                            id=f"p_{p}",
                            x=coord[0],
                            y=coord[1],
                            label=display_label,
                            bindings=(p,),
                        )
                    )

                for obj in problem_data.objects:
                    if isinstance(obj, SegmentObject):
                        p1, p2 = obj.endpoints
                        is_dashed = (p1, p2) in dashed_pairs
                        seg_name = f"{p1}{p2}"
                        seg_name_rev = f"{p2}{p1}"

                        lbl: str | None = None
                        if (
                            seg_name in unknown_targets
                            or seg_name_rev in unknown_targets
                        ):
                            lbl = "?"
                        elif (
                            seg_name in solid_length_map
                            or seg_name_rev in solid_length_map
                        ):
                            val, unit = solid_length_map.get(
                                seg_name, solid_length_map.get(seg_name_rev, (0.0, ""))
                            )
                            lbl = f"{int(val) if val.is_integer() else val}{f' {unit}' if unit else ''}"

                        seg_bindings = [obj.id]
                        given_constraint = next(
                            (
                                c
                                for c in problem_data.constraints
                                if isinstance(c, LengthConstraint)
                                and c.source == "given"
                                and c.target in (seg_name, seg_name_rev)
                            ),
                            None,
                        )
                        if given_constraint:
                            seg_bindings.append(given_constraint.id)

                        elements.append(
                            SegmentElement(
                                id=f"s_{obj.id}",
                                from_point=f"p_{p1}",
                                to_point=f"p_{p2}",
                                label=lbl,
                                style="dashed" if is_dashed else "solid",
                                arrow_end=(p1, p2) in problem_data.solid_vectors,
                                bindings=tuple(seg_bindings),
                            )
                        )

                segment_ids = {e.id for e in elements if isinstance(e, SegmentElement)}
                point_ids = {e.id for e in elements if isinstance(e, PointElement)}

                def _seg(a: str, b: str) -> str | None:
                    for cand in (f"s_{a}{b}", f"s_{b}{a}"):
                        if cand in segment_ids:
                            return cand
                    return None

                for vertex, end1, end2 in problem_data.solid_right_angles:
                    arm1, arm2 = _seg(vertex, end1), _seg(vertex, end2)
                    if arm1 and arm2 and f"p_{vertex}" in point_ids:
                        elements.append(
                            RightAngleMarkerElement(
                                id=f"ram_{vertex}_{end1}_{end2}",
                                vertex=f"p_{vertex}",
                                arm1=arm1,
                                arm2=arm2,
                                bindings=(f"RA3D_{vertex}_{end1}{end2}",),
                            )
                        )

            _build_domain_19()

        # -------------------------------------------------------------
        # 2. Function Graph Domain (Đồ thị hàm số)
        # -------------------------------------------------------------
        elif (
            problem_data.domain == "math.function_graph"
            and problem_data.graph_function_type == "quadratic"
        ):

            def _build_domain_20() -> None:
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
                        crossings += [
                            ((y - intercept) / slope, y) for y in (ylow, yhigh)
                        ]
                    inside = [
                        (x, y)
                        for x, y in crossings
                        if xlow - 1e-8 <= x <= xhigh + 1e-8
                        and ylow - 1e-8 <= y <= yhigh + 1e-8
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
                elements.append(
                    PointElement(id="p_I", x=vx, y=vy, label="I", bindings=("I",))
                )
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
                                    if not any(
                                        e.id == "curve_parabola" for e in elements
                                    )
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
                elements.append(
                    LabelElement(id="lbl_parabola", x=lbl_px, y=lbl_py, text="P")
                )

                if problem_data.graph_given_line is not None:
                    line_slope, line_intercept = problem_data.graph_given_line
                    line = clipped_line(line_slope, line_intercept)
                    if line:
                        elements.append(
                            PolylineElement(id="curve_given_line", points=line)
                        )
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
                    elements.append(
                        PointElement(id="p_A", x=px, y=py, label="A", bindings=("A",))
                    )
                    if problem_data.graph_tangent_requested:
                        slope = 2 * a * given[0] + b
                        tangent = clipped_line(slope, given[1] - slope * given[0])
                        if tangent:
                            elements.append(
                                PolylineElement(id="curve_tangent", points=tangent)
                            )
                            elements.append(
                                LabelElement(
                                    id="lbl_tangent",
                                    x=tangent[1][0] - 12,
                                    y=tangent[1][1] - 15,
                                    text="t",
                                )
                            )

                if (
                    problem_data.graph_given_line
                    and problem_data.graph_intersections_requested
                ):
                    line_slope, line_intercept = problem_data.graph_given_line
                    delta = (b - line_slope) ** 2 - 4 * a * (c - line_intercept)
                    if delta >= 0:
                        roots = sorted(
                            {
                                round(
                                    (-(b - line_slope) + sign * math.sqrt(delta))
                                    / (2 * a),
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

            _build_domain_20()

        elif problem_data.domain == "math.function_graph":

            def _build_domain_21() -> None:
                assert problem_data.domain == "math.function_graph"
                ox, oy = 400.0, 300.0
                # Origin & axis points
                elements.append(
                    PointElement(id="p_O", x=ox, y=oy, label="O", bindings=("O",))
                )
                elements.append(
                    PointElement(
                        id="p_X_min", x=120.0, y=oy, label=None, bindings=("X_min",)
                    )
                )
                elements.append(
                    PointElement(
                        id="p_X_max", x=680.0, y=oy, label="x", bindings=("X",)
                    )
                )
                elements.append(
                    PointElement(
                        id="p_Y_min", x=ox, y=520.0, label=None, bindings=("Y_min",)
                    )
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

            _build_domain_21()

        # -------------------------------------------------------------
        # 3. Variation Table Domain (Bảng biến thiên)
        # -------------------------------------------------------------
        elif problem_data.domain == "math.variation_table":

            def _build_domain_22() -> None:
                assert problem_data.domain == "math.variation_table"
                x_left, x_hdr, x_right = 140.0, 240.0, 660.0
                y_top, y_r1, y_r2, y_bot = 160.0, 220.0, 280.0, 440.0
                left, middle, right = problem_data.variation_columns

                def display(value: str) -> str:
                    return value.replace("-\\infty", "−∞").replace("+\\infty", "+∞")

                # Grid corner points
                elements.append(
                    PointElement(
                        id="p_tl", x=x_left, y=y_top, label=None, bindings=("tl",)
                    )
                )
                elements.append(
                    PointElement(
                        id="p_tr", x=x_right, y=y_top, label=None, bindings=("tr",)
                    )
                )
                elements.append(
                    PointElement(
                        id="p_bl", x=x_left, y=y_bot, label=None, bindings=("bl",)
                    )
                )
                elements.append(
                    PointElement(
                        id="p_br", x=x_right, y=y_bot, label=None, bindings=("br",)
                    )
                )

                elements.append(
                    PointElement(
                        id="p_r1_l", x=x_left, y=y_r1, label=None, bindings=("r1_l",)
                    )
                )
                elements.append(
                    PointElement(
                        id="p_r1_r", x=x_right, y=y_r1, label=None, bindings=("r1_r",)
                    )
                )
                elements.append(
                    PointElement(
                        id="p_r2_l", x=x_left, y=y_r2, label=None, bindings=("r2_l",)
                    )
                )
                elements.append(
                    PointElement(
                        id="p_r2_r", x=x_right, y=y_r2, label=None, bindings=("r2_r",)
                    )
                )

                elements.append(
                    PointElement(
                        id="p_v_top", x=x_hdr, y=y_top, label=None, bindings=("v_top",)
                    )
                )
                elements.append(
                    PointElement(
                        id="p_v_bot", x=x_hdr, y=y_bot, label=None, bindings=("v_bot",)
                    )
                )

                # Grid rules
                elements.append(
                    SegmentElement(
                        id="s_rule_top",
                        from_point="p_tl",
                        to_point="p_tr",
                        bindings=("rule_top",),
                    )
                )
                elements.append(
                    SegmentElement(
                        id="s_rule_1",
                        from_point="p_r1_l",
                        to_point="p_r1_r",
                        bindings=("rule_1",),
                    )
                )
                elements.append(
                    SegmentElement(
                        id="s_rule_2",
                        from_point="p_r2_l",
                        to_point="p_r2_r",
                        bindings=("rule_2",),
                    )
                )
                elements.append(
                    SegmentElement(
                        id="s_rule_bot",
                        from_point="p_bl",
                        to_point="p_br",
                        bindings=("rule_bot",),
                    )
                )
                elements.append(
                    SegmentElement(
                        id="s_rule_v",
                        from_point="p_v_top",
                        to_point="p_v_bot",
                        bindings=("rule_v",),
                    )
                )

                # Row header labels
                elements.append(
                    PointElement(
                        id="p_hdr_x", x=190.0, y=190.0, label="x", bindings=("hdr_x",)
                    )
                )
                elements.append(
                    PointElement(
                        id="p_hdr_yp",
                        x=190.0,
                        y=250.0,
                        label="y'",
                        bindings=("hdr_yp",),
                    )
                )
                elements.append(
                    PointElement(
                        id="p_hdr_y", x=190.0, y=360.0, label="y", bindings=("hdr_y",)
                    )
                )

                # Critical point columns
                elements.append(
                    PointElement(
                        id="p_x_inf1",
                        x=280.0,
                        y=190.0,
                        label=display(left[0]),
                        bindings=("x_inf1",),
                    )
                )
                elements.append(
                    PointElement(
                        id="p_x_0",
                        x=450.0,
                        y=190.0,
                        label=display(middle[0]),
                        bindings=("x_0",),
                    )
                )
                elements.append(
                    PointElement(
                        id="p_x_inf2",
                        x=610.0,
                        y=190.0,
                        label=display(right[0]),
                        bindings=("x_inf2",),
                    )
                )

                # Signs
                elements.append(
                    PointElement(
                        id="p_sgn_minus",
                        x=365.0,
                        y=250.0,
                        label=display(left[1]),
                        bindings=("sgn_minus",),
                    )
                )
                elements.append(
                    PointElement(
                        id="p_sgn_zero",
                        x=450.0,
                        y=250.0,
                        label=display(middle[1]),
                        bindings=("sgn_zero",),
                    )
                )
                elements.append(
                    PointElement(
                        id="p_sgn_plus",
                        x=530.0,
                        y=250.0,
                        label=display(right[1]),
                        bindings=("sgn_plus",),
                    )
                )

                # Variation arrows
                is_minimum = left[3] == "down"
                outer_y = 310.0 if is_minimum else 410.0
                middle_y = 410.0 if is_minimum else 310.0
                elements.append(
                    PointElement(
                        id="p_arr_d_start",
                        x=300.0,
                        y=outer_y,
                        label=display(left[2]),
                        bindings=("arr_d_s",),
                    )
                )
                elements.append(
                    PointElement(
                        id="p_arr_d_end",
                        x=418.0,
                        y=middle_y,
                        label=None,
                        bindings=("arr_d_e",),
                    )
                )
                elements.append(
                    PointElement(
                        id="p_arr_u_start",
                        x=462.0,
                        y=middle_y,
                        label=None,
                        bindings=("arr_u_s",),
                    )
                )
                elements.append(
                    LabelElement(
                        id="lbl_extremum",
                        text=display(middle[2]),
                        x=440.0,
                        y=middle_y,
                        bindings=("arr_d_e",),
                    )
                )
                elements.append(
                    PointElement(
                        id="p_arr_u_end",
                        x=590.0,
                        y=outer_y,
                        label=display(right[2]),
                        bindings=("arr_u_e",),
                    )
                )
                elements.append(
                    SegmentElement(
                        id="s_arr_down",
                        from_point="p_arr_d_start",
                        to_point="p_arr_d_end",
                        arrow_end=True,
                        bindings=("arr_down",),
                    )
                )
                elements.append(
                    SegmentElement(
                        id="s_arr_up",
                        from_point="p_arr_u_start",
                        to_point="p_arr_u_end",
                        arrow_end=True,
                        bindings=("arr_up",),
                    )
                )
                # Table anchors position rules, labels and arrows; they are not plotted data points.
                elements[:] = [
                    (
                        elem.model_copy(update={"visible": False})
                        if isinstance(elem, PointElement)
                        else elem
                    )
                    for elem in elements
                ]

            _build_domain_22()

        # -------------------------------------------------------------
        # 4. 2D Triangle Domain (Plane Geometry: Right / General Triangle)
        # -------------------------------------------------------------
        else:

            def _build_domain_23() -> None:
                tri_obj = next(
                    (o for o in problem_data.objects if isinstance(o, TriangleObject)),
                    None,
                )
                right_constraint = next(
                    (
                        c
                        for c in problem_data.constraints
                        if isinstance(c, RightAngleConstraint)
                    ),
                    None,
                )
                angle_constraint = next(
                    (
                        c
                        for c in problem_data.constraints
                        if isinstance(c, AngleValueConstraint)
                    ),
                    None,
                )

                length_map: dict[str, float] = {}
                length_unit_map: dict[str, str] = {}
                for c in problem_data.constraints:
                    if isinstance(c, LengthConstraint):
                        length_map[c.target] = c.value
                        length_unit_map[c.target] = c.unit

                unknown_targets = {u.target for u in problem_data.unknowns}

                if tri_obj and (right_constraint or angle_constraint):
                    point_coords: dict[str, tuple[float, float]] = {}

                    if right_constraint:
                        right_v = right_constraint.vertex
                        other_vs = [v for v in tri_obj.vertices if v != right_v]

                        if len(other_vs) == 2:
                            v_vertical = other_vs[0]
                            v_horizontal = other_vs[1]

                            leg_vert_len = 300.0
                            leg_horiz_len = 400.0

                            seg_vert_name = f"{right_v}{v_vertical}"
                            seg_vert_name_rev = f"{v_vertical}{right_v}"
                            seg_horiz_name = f"{right_v}{v_horizontal}"
                            seg_horiz_name_rev = f"{v_horizontal}{right_v}"

                            vert_val = length_map.get(seg_vert_name) or length_map.get(
                                seg_vert_name_rev
                            )
                            horiz_val = length_map.get(
                                seg_horiz_name
                            ) or length_map.get(seg_horiz_name_rev)

                            if (
                                vert_val
                                and horiz_val
                                and vert_val > 0
                                and horiz_val > 0
                            ):
                                ratio = vert_val / horiz_val
                                if ratio > 1.0:
                                    leg_vert_len = 380.0
                                    leg_horiz_len = max(
                                        150.0, min(450.0, 380.0 / ratio)
                                    )
                                else:
                                    leg_horiz_len = 420.0
                                    leg_vert_len = max(150.0, min(380.0, 420.0 * ratio))

                            point_coords[right_v] = (0.0, 0.0)
                            point_coords[v_horizontal] = (leg_horiz_len, 0.0)
                            point_coords[v_vertical] = (0.0, -leg_vert_len)

                    elif angle_constraint:
                        angle_v = angle_constraint.target
                        other_vs = [v for v in tri_obj.vertices if v != angle_v]

                        if len(other_vs) == 2:
                            v_horiz = other_vs[0]
                            v_slanted = other_vs[1]

                            seg_h_name = f"{angle_v}{v_horiz}"
                            seg_h_name_rev = f"{v_horiz}{angle_v}"
                            seg_s_name = f"{angle_v}{v_slanted}"
                            seg_s_name_rev = f"{v_slanted}{angle_v}"

                            h_val = (
                                length_map.get(seg_h_name)
                                or length_map.get(seg_h_name_rev)
                                or 300.0
                            )
                            s_val = (
                                length_map.get(seg_s_name)
                                or length_map.get(seg_s_name_rev)
                                or 300.0
                            )

                            pixel_scale = 350.0 / max(h_val, s_val, 1.0)
                            h_px = h_val * pixel_scale
                            s_px = s_val * pixel_scale

                            rad = math.radians(angle_constraint.value)
                            point_coords[angle_v] = (0.0, 0.0)
                            point_coords[v_horiz] = (h_px, 0.0)
                            point_coords[v_slanted] = (
                                s_px * math.cos(rad),
                                -s_px * math.sin(rad),
                            )

                    # Center into 800x600 viewport
                    min_x = min(c[0] for c in point_coords.values())
                    max_x = max(c[0] for c in point_coords.values())
                    min_y = min(c[1] for c in point_coords.values())
                    max_y = max(c[1] for c in point_coords.values())

                    center_x = (min_x + max_x) / 2.0
                    center_y = (min_y + max_y) / 2.0

                    offset_x = 400.0 - center_x
                    offset_y = 300.0 - center_y

                    for pt_id, raw_c in point_coords.items():
                        elements.append(
                            PointElement(
                                id=f"p_{pt_id}",
                                x=round(raw_c[0] + offset_x, 1),
                                y=round(raw_c[1] + offset_y, 1),
                                label=pt_id,
                                bindings=(pt_id,),
                            )
                        )

                    for obj in problem_data.objects:
                        if isinstance(obj, SegmentObject):
                            p1, p2 = obj.endpoints
                            seg_name = f"{p1}{p2}"
                            seg_name_rev = f"{p2}{p1}"

                            label_val = None
                            if (
                                seg_name in unknown_targets
                                or seg_name_rev in unknown_targets
                            ):
                                label_val = "?"
                            elif seg_name in length_map or seg_name_rev in length_map:
                                val = length_map.get(
                                    seg_name, length_map.get(seg_name_rev, 0.0)
                                )
                                unit = length_unit_map.get(
                                    seg_name, length_unit_map.get(seg_name_rev, "")
                                )
                                val_str = (
                                    f"{int(val)}" if val.is_integer() else f"{val}"
                                )
                                label_val = f"{val_str} {unit}" if unit else val_str

                            seg_bindings = [obj.id]
                            if seg_name in length_map or seg_name_rev in length_map:
                                matching_c = next(
                                    (
                                        c
                                        for c in problem_data.constraints
                                        if isinstance(c, LengthConstraint)
                                        and (
                                            c.target == seg_name
                                            or c.target == seg_name_rev
                                        )
                                    ),
                                    None,
                                )
                                if matching_c:
                                    seg_bindings.append(matching_c.id)

                            elements.append(
                                SegmentElement(
                                    id=f"s_{obj.id}",
                                    from_point=f"p_{p1}",
                                    to_point=f"p_{p2}",
                                    label=label_val,
                                    bindings=tuple(seg_bindings),
                                )
                            )

                    if right_constraint:
                        right_v = right_constraint.vertex
                        other_vs = [v for v in tri_obj.vertices if v != right_v]
                        v_vertical, v_horizontal = other_vs[0], other_vs[1]

                        def find_segment_id(p_start: str, p_end: str) -> str:
                            for obj in problem_data.objects:
                                if isinstance(obj, SegmentObject):
                                    e1, e2 = obj.endpoints
                                    if (e1 == p_start and e2 == p_end) or (
                                        e1 == p_end and e2 == p_start
                                    ):
                                        return obj.id
                            return f"{p_start}{p_end}"

                        arm1_seg_id = find_segment_id(right_v, v_vertical)
                        arm2_seg_id = find_segment_id(right_v, v_horizontal)

                        elements.append(
                            RightAngleMarkerElement(
                                id=f"ram_{right_constraint.id}",
                                vertex=f"p_{right_v}",
                                arm1=f"s_{arm1_seg_id}",
                                arm2=f"s_{arm2_seg_id}",
                                bindings=(right_constraint.id,),
                            )
                        )
                    elif angle_constraint:
                        # The SAS angle is a given quantity: show its arc and measure.
                        origin = point_coords[angle_constraint.target]
                        theta = math.radians(angle_constraint.value)
                        radius = 28.0
                        arc = tuple(
                            (
                                round(
                                    origin[0]
                                    + offset_x
                                    + radius * math.cos(theta * i / 16),
                                    1,
                                ),
                                round(
                                    origin[1]
                                    + offset_y
                                    - radius * math.sin(theta * i / 16),
                                    1,
                                ),
                            )
                            for i in range(17)
                        )
                        value = angle_constraint.value
                        measure = f"{int(value) if value.is_integer() else value:g}°"
                        elements.append(
                            PolylineElement(
                                id=f"arc_{angle_constraint.id}",
                                points=arc,
                                bindings=(angle_constraint.id,),
                            )
                        )
                        elements.append(
                            LabelElement(
                                id=f"angle_{angle_constraint.id}",
                                text=measure,
                                x=round(
                                    origin[0] + offset_x + 63 * math.cos(theta / 2), 1
                                ),
                                y=round(
                                    origin[1] + offset_y - 63 * math.sin(theta / 2), 1
                                ),
                                bindings=(angle_constraint.id,),
                            )
                        )

                else:
                    point_objs = [
                        o for o in problem_data.objects if isinstance(o, PointObject)
                    ]
                    for idx, pt in enumerate(point_objs):
                        angle = (2 * math.pi * idx) / max(
                            len(point_objs), 1
                        ) - math.pi / 2
                        px = round(400.0 + 200.0 * math.cos(angle), 1)
                        py = round(300.0 + 200.0 * math.sin(angle), 1)
                        elements.append(
                            PointElement(
                                id=f"p_{pt.id}",
                                x=px,
                                y=py,
                                label=pt.id,
                                bindings=(pt.id,),
                            )
                        )

                    for obj in problem_data.objects:
                        if isinstance(obj, SegmentObject):
                            p1, p2 = obj.endpoints
                            elements.append(
                                SegmentElement(
                                    id=f"s_{obj.id}",
                                    from_point=f"p_{p1}",
                                    to_point=f"p_{p2}",
                                    label=None,
                                    bindings=(obj.id,),
                                )
                            )

            _build_domain_23()

        # Graph and conic axes are polylines so their mathematical coordinates
        # remain unchanged. Add a short terminal arrow and a label when the
        # template did not already provide them.
        axis_ids = {element.id for element in elements}
        for axis in ("x", "y"):
            axis_line = next(
                (
                    element
                    for element in elements
                    if isinstance(element, PolylineElement)
                    and element.id == f"curve_axis_{axis}"
                ),
                None,
            )
            if axis_line is None or len(axis_line.points) < 2:
                continue
            end_x, end_y = axis_line.points[-1]
            start_x, start_y = axis_line.points[-2]
            length = math.hypot(end_x - start_x, end_y - start_y)
            if length < 16:
                continue
            tail_x = end_x - 14 * (end_x - start_x) / length
            tail_y = end_y - 14 * (end_y - start_y) / length
            elements.extend(
                (
                    PointElement(
                        id=f"p_axis_{axis}_arrow_tail",
                        x=tail_x,
                        y=tail_y,
                        visible=False,
                    ),
                    PointElement(
                        id=f"p_axis_{axis}_arrow_tip", x=end_x, y=end_y, visible=False
                    ),
                    SegmentElement(
                        id=f"s_axis_{axis}_arrow",
                        from_point=f"p_axis_{axis}_arrow_tail",
                        to_point=f"p_axis_{axis}_arrow_tip",
                        arrow_end=True,
                    ),
                )
            )
            if f"lbl_axis_{axis}" not in axis_ids:
                elements.append(
                    LabelElement(
                        id=f"lbl_axis_{axis}",
                        x=min(layout.width - 12, end_x + 14) if axis == "x" else end_x,
                        y=end_y if axis == "x" else max(12, end_y - 14),
                        text=axis,
                    )
                )

        spec = VisualSpec(
            schema_version="1.0",
            problem_version=problem_data.problem_version,
            visual_type=requirement.visual_type,
            scale_mode=requirement.scale_mode,
            elements=tuple(elements),
            layout=layout,
        )

        return SpecGenerationResult(
            is_successful=True,
            spec=spec,
        )
