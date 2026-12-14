"""Linear systems and linear regions in Oxy."""

from __future__ import annotations

import math
from typing import Literal

from app.schemas.stem_visual import (
    PointElement,
    PolylineElement,
    ProblemData,
    SegmentElement,
    TypedSpecElement,
    ViewportLayout,
)


def build_linear_system(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a linear system figure."""
    assert problem_data.domain == "math.linear_system"

    def screen(x: float, y: float) -> tuple[float, float]:
        return (round(400 + 48 * x, 2), round(300 - 48 * y, 2))

    elements.append(PolylineElement(id="curve_axis_x", points=((160, 300), (640, 300))))
    elements.append(PolylineElement(id="curve_axis_y", points=((400, 540), (400, 60))))
    for index, (la, lb, lc, l_operator) in enumerate(problem_data.linear_system):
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
                        "solid" if l_operator in ("<=", ">=", "≤", "≥") else "dashed"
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
            if included_system(hatch_start[0], hatch_start[1]) and included_system(
                hatch_end[0], hatch_end[1]
            ):
                elements.append(
                    PolylineElement(
                        id=f"curve_hatch_{i + 5}_{j + 5}",
                        points=(
                            screen(hatch_start[0], hatch_start[1]),
                            screen(hatch_end[0], hatch_end[1]),
                        ),
                    )
                )


def build_linear_region(
    problem_data: ProblemData, elements: list[TypedSpecElement], layout: ViewportLayout
) -> None:
    """Elements of a linear region figure."""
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
            if included_region(p_pt[0], p_pt[1]) and included_region(q_pt[0], q_pt[1]):
                add_region_line(
                    f"hatch_{i + 5}_{j + 5}",
                    screen_region(p_pt[0], p_pt[1]),
                    screen_region(q_pt[0], q_pt[1]),
                )
