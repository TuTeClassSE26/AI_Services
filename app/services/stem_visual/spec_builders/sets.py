"""Venn diagrams and number lines."""

from __future__ import annotations

import ast
import math
import re

from app.schemas.stem_visual import (
    LabelElement,
    PointElement,
    PolylineElement,
    ProblemData,
    SegmentElement,
    TypedSpecElement,
    ViewportLayout,
)


def build_venn_cardinality(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a venn cardinality figure."""
    assert (
        problem_data.domain == "math.venn_cardinality"
        and problem_data.venn_cardinality is not None
    )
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


def build_venn(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a venn figure."""
    assert problem_data.domain == "math.venn" and problem_data.venn_data is not None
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
        expression = re.sub(r"([A-C])\s*-\s*([A-C])", r"(\1 and not \2)", expression)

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


def build_number_line(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a number line figure."""
    assert (
        problem_data.domain == "math.number_line"
        and problem_data.number_line_data is not None
    )
    mode, values, closed = problem_data.number_line_data
    displayed_values = values + tuple(
        bound for interval in problem_data.number_line_result for bound in interval[:2]
    )
    displayed_closed = closed + tuple(
        flag for interval in problem_data.number_line_result for flag in interval[2:]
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
                y=(450 if mode in ("sequence_graph", "interval", "intervals") else 300),
                visible=False,
            ),
            PointElement(
                id="p_number_end",
                x=700,
                y=(450 if mode in ("sequence_graph", "interval", "intervals") else 300),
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
                y=(450 if mode in ("sequence_graph", "interval", "intervals") else 300),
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
            left, right = r1 - 0.3 * max(r2 - r1, 1.0), r2 + 0.3 * max(r2 - r1, 1.0)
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
                y_value = 110.0 - height_scale * (x_value - r1) * (x_value - r2)
                if 55 <= y_value <= 185:
                    parabola.append((number_x(x_value), round(y_value, 2)))
            if len(parabola) >= 2:
                elements.append(
                    PolylineElement(id="curve_parabola_sign", points=tuple(parabola))
                )
        for interval_index in range(len(displayed_values) // 2):
            a, b = displayed_values[2 * interval_index : 2 * interval_index + 2]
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
                    elements.append(PointElement(id=f"p_interval_{index}", x=x, y=y))
                else:
                    elements.append(
                        PolylineElement(
                            id=f"curve_interval_open_{index}",
                            points=tuple(
                                (
                                    round(
                                        x + 5 * math.cos(2 * math.pi * i / 24),
                                        2,
                                    ),
                                    round(
                                        y + 5 * math.sin(2 * math.pi * i / 24),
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
            elements.append(PolylineElement(id=f"box_{name}", points=(start, end)))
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
            PolylineElement(id="curve_axis_y", points=((180, 530), (180, 70)))
        )
        ymin, ymax = min(0.0, *values), max(values)
        yspan = max(1.0, ymax - ymin)
        for index, value in enumerate(values, start=1):
            x = 180 + index * 85
            term_y = round(450 - 300 * (value - ymin) / yspan, 2)
            elements.append(
                PointElement(id=f"p_term_{index}", x=x, y=term_y, label=f"M{index}")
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
            elements.append(PointElement(id=f"p_number_{index}", x=x, y=300))
            elements.append(
                LabelElement(id=f"lbl_number_{index}", x=x, y=324, text=f"{value:g}")
            )
