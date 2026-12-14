"""Round schematics: unit circles, a Ferris wheel, a spinner, circles and spheres."""

from __future__ import annotations

import math
from fractions import Fraction
from typing import Literal

from app.schemas.stem_visual import (
    LabelElement,
    PointElement,
    PolylineElement,
    ProblemData,
    SegmentElement,
    TypedSpecElement,
    ViewportLayout,
)


def build_round_schematic(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a round schematic figure."""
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
        elements.append(PointElement(id="p_O", x=center_x, y=center_y, label="O"))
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
                PolylineElement(id="curve_axis_x", points=((130, cy), (590, cy))),
                PolylineElement(id="curve_axis_y", points=((cx, 85), (cx, 495))),
                PointElement(id="p_O", x=cx, y=cy, label="O", bindings=("O",)),
                LabelElement(
                    id="lbl_given_equation",
                    x=35,
                    y=35,
                    text="2cos(x)cos(x)-3sin(x)+1=0",
                ),
                LabelElement(id="lbl_given_interval", x=35, y=565, text="0<=x<2π"),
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
                PolylineElement(id="curve_axis_x", points=((170, cy), (630, cy))),
                PolylineElement(id="curve_axis_y", points=((cx, 530), (cx, 70))),
                PointElement(id="p_O", x=cx, y=cy, label="O", bindings=("O",)),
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

    elif kind == "ferris_wheel_motion" and problem_data.wheel_data is not None:
        radius_m, height_m, period_s, duration_s, phase_deg = problem_data.wheel_data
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
                PolylineElement(id="curve_radius_OB", points=((cx, cy), (bx, by))),
                PolylineElement(
                    id="curve_center_height",
                    points=((cx, cy), (cx, ground_y)),
                    style="dashed",
                ),
                PointElement(id="p_O", x=cx, y=cy, label="O", bindings=("O",)),
                PointElement(
                    id="p_A",
                    x=cx,
                    y=round(cy + wheel_r, 2),
                    label="A",
                    bindings=("A",),
                ),
                PointElement(id="p_B", x=bx, y=by, label="B", bindings=("B",)),
                LabelElement(id="lbl_ground", x=80, y=ground_y + 20, text="ground"),
                LabelElement(id="lbl_radius", x=95, y=75, text=f"R={radius_m:g}m"),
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
                    cx + 66 * math.cos(math.radians(-90 + phase_deg * i / 24)),
                    2,
                ),
                round(
                    cy - 66 * math.sin(math.radians(-90 + phase_deg * i / 24)),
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
                PolylineElement(id="curve_time_axis", points=((425, 480), (780, 480))),
                PolylineElement(
                    id="curve_height_axis", points=((430, 505), (430, 180))
                ),
                LabelElement(id="lbl_time_start", x=430, y=502, text="0"),
                LabelElement(id="lbl_time_end", x=760, y=502, text=f"{duration_s:g}s"),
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
                PointElement(id=f"p_{name}", x=px, y=py, label=name, bindings=(name,))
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
            ((c / s, 1) if kind == "unit_circle_variable" else (1.65 * c, 1.65 * s)),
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
                LabelElement(id="lbl_symbolic", x=590, y=120, text="0<alpha<π/2"),
                LabelElement(id="lbl_ef", x=590, y=240, text="EF perpendicular OM"),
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

        def at(degrees: float, distance: float = radius) -> tuple[float, float]:
            theta = math.radians(degrees)
            return (
                round(origin[0] + distance * math.cos(theta), 2),
                round(origin[1] - distance * math.sin(theta), 2),
            )

        def dot(name: str, xy: tuple[float, float], label: str | None = None) -> None:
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
                PolylineElement(id=f"curve_{name}", points=(start, end), style=style)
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
                LabelElement(id="lbl_horizontal_upper", x=180, y=214, text="y=1/2"),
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
                PointElement(id="p_O", x=cx, y=cy, label="O", bindings=("O",))
            )
            elements.append(
                PointElement(id="p_A", x=356.0, y=126.75, label="A", bindings=("A",))
            )
            elements.append(
                PointElement(id="p_B", x=246.0, y=390.75, label="B", bindings=("B",))
            )
            elements.append(
                PointElement(id="p_C", x=554.0, y=390.75, label="C", bindings=("C",))
            )
            elements.append(
                PointElement(id="p_H", x=356.0, y=390.75, label="H", bindings=("H",))
            )
            elements.append(
                PointElement(id="p_M", x=400.0, y=390.75, label="M", bindings=("M",))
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
                PointElement(id="p_O", x=400, y=300, label="O", bindings=("O",))
            )
            elements.append(
                PointElement(id="p_A", x=580, y=300, label="A", bindings=("A",))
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
                PolylineElement(id="curve_axis_x", points=((170, 300), (630, 300)))
            )
            elements.append(
                PolylineElement(id="curve_axis_y", points=((400, 530), (400, 70)))
            )
            elements.extend(
                (
                    LabelElement(id="lbl_axis_x", x=666, y=296, text="cos"),
                    LabelElement(id="lbl_axis_y", x=400, y=38, text="sin"),
                    LabelElement(id="lbl_unit_pi", x=195, y=323, text="π"),
                    LabelElement(id="lbl_unit_pi_half", x=440, y=104, text="π/2"),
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
                                PointElement(id="p_H", x=x, y=300, label="H"),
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
                    pi_fraction = Fraction(angle_value / 180).limit_denominator(24)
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
                            x=round(400 + label_radius * math.cos(theta), 2),
                            y=round(300 - label_radius * math.sin(theta), 2),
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
                        PolylineElement(id=f"curve_angle_{circle_index}", points=arc)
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
                section_radius = math.sqrt(sphere[3] ** 2 - relative_height**2)
                section_y = round(300 - 180 * relative_height / sphere[3], 2)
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
