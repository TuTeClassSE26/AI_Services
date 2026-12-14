"""Spec Generator generating restricted non-executable VisualSpec from ProblemData & VisualRequirement."""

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
    VisualRequirement,
    VisualSpec,
)
from app.services.stem_visual.spec_builders import build_elements
from app.services.stem_visual_stages import SpecGenerationResult, SpecGeneratorProtocol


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

        build_elements(problem_data, elements, layout)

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
            if f"curve_axis_{axis}_2" in axis_ids:
                # A figure description drew this axis with its own arrowhead and name.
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
