"""Sign tables, rational sign charts and variation tables."""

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
    _quadratic_graph_sign_scaffold,
)


def build_rational_sign(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a rational sign figure."""
    assert (
        problem_data.domain == "math.rational_sign"
        and problem_data.rational_sign is not None
    )
    a, b, c, d = problem_data.rational_sign
    zero, pole = -b / a, -d / c
    critical = sorted(set((zero, pole)))
    xs = [280 + 300 * (i + 1) / (len(critical) + 1) for i in range(len(critical))]

    def add_rat_label(name: str, x: float, y: float, value: str) -> None:
        elements.append(
            PointElement(id=f"p_{name}", x=x, y=y, label=value, bindings=(name,))
        )

    for name, start, end in (
        ("top", (140, 175), (660, 175)),
        ("mid", (140, 265), (660, 265)),
        ("bottom", (140, 405), (660, 405)),
        ("header", (235, 175), (235, 405)),
    ):
        elements.append(PolylineElement(id=f"curve_{name}", points=(start, end)))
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
        add_rat_label(f"value_{i}", px, 335, "||" if abs(value - pole) < 1e-9 else "0")
    bounds = [
        critical[0] - 1,
        *((critical[i] + critical[i + 1]) / 2 for i in range(len(critical) - 1)),
        critical[-1] + 1,
    ]
    positions = [320, 445, 570] if len(critical) == 2 else [350, 550]
    for i, (value, px) in enumerate(zip(bounds, positions, strict=True)):
        sign = (a * value + b) / (c * value + d)
        add_rat_label(f"sign_{i}", px, 335, "+" if sign > 0 else "-")


def build_sign_table_with_graph(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Sign table of a quadratic drawn with its graph or its number line."""
    assert (
        problem_data.domain == "math.sign_table"
        and problem_data.sign_quadratic is not None
        and (
            problem_data.sign_graph_requested or problem_data.sign_number_line_requested
        )
    )
    elements.extend(
        _quadratic_graph_sign_scaffold(
            problem_data.sign_quadratic,
            problem_data.sign_graph_requested,
            problem_data.sign_number_line_requested,
        )
    )


def build_sign_table(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a sign table figure."""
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

    def rule(name: str, start: tuple[float, float], end: tuple[float, float]) -> None:
        elements.append(PolylineElement(id=f"curve_{name}", points=(start, end)))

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


def build_variation_table(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a variation table figure."""
    assert problem_data.domain == "math.variation_table"
    x_left, x_hdr, x_right = 140.0, 240.0, 660.0
    y_top, y_r1, y_r2, y_bot = 160.0, 220.0, 280.0, 440.0
    left, middle, right = problem_data.variation_columns

    def display(value: str) -> str:
        return value.replace("-\\infty", "−∞").replace("+\\infty", "+∞")

    # Grid corner points
    elements.append(
        PointElement(id="p_tl", x=x_left, y=y_top, label=None, bindings=("tl",))
    )
    elements.append(
        PointElement(id="p_tr", x=x_right, y=y_top, label=None, bindings=("tr",))
    )
    elements.append(
        PointElement(id="p_bl", x=x_left, y=y_bot, label=None, bindings=("bl",))
    )
    elements.append(
        PointElement(id="p_br", x=x_right, y=y_bot, label=None, bindings=("br",))
    )

    elements.append(
        PointElement(id="p_r1_l", x=x_left, y=y_r1, label=None, bindings=("r1_l",))
    )
    elements.append(
        PointElement(id="p_r1_r", x=x_right, y=y_r1, label=None, bindings=("r1_r",))
    )
    elements.append(
        PointElement(id="p_r2_l", x=x_left, y=y_r2, label=None, bindings=("r2_l",))
    )
    elements.append(
        PointElement(id="p_r2_r", x=x_right, y=y_r2, label=None, bindings=("r2_r",))
    )

    elements.append(
        PointElement(id="p_v_top", x=x_hdr, y=y_top, label=None, bindings=("v_top",))
    )
    elements.append(
        PointElement(id="p_v_bot", x=x_hdr, y=y_bot, label=None, bindings=("v_bot",))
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
        PointElement(id="p_hdr_x", x=190.0, y=190.0, label="x", bindings=("hdr_x",))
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
        PointElement(id="p_hdr_y", x=190.0, y=360.0, label="y", bindings=("hdr_y",))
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
