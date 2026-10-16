"""Two lines and one circle share one accurate Oxy visual."""

import pytest
from app.schemas.stem_visual import PolylineElement, VisualPolicy, VisualStatus
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.templates.line_circle import parse_line_circle_evidence
from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)

STEM = (
    r"Trong mặt phẳng tọa độ Oxy, cho đường thẳng d_{1}: 2x-y+1=0, "
    r"đường thẳng d_{2}: x+2y-4=0 và đường tròn (C): "
    r"(x-1)^{2}+(y+2)^{2}=9. Hãy xét tính đúng sai của các mệnh đề sau."
)


def test_parser_extracts_only_given_equations():
    evidence = parse_line_circle_evidence(STEM)
    assert evidence.match_status == TemplateMatchStatus.SUPPORTED
    assert evidence.lines == ((2.0, -1.0, 1.0), (1.0, 2.0, -4.0))
    assert evidence.circle == (1.0, -2.0, 3.0)
    assert (
        parse_line_circle_evidence(STEM.replace("=9", "=-9")).match_status
        != TemplateMatchStatus.SUPPORTED
    )


@pytest.mark.asyncio
async def test_lines_and_circle_generate_one_unanswered_visual():
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(STEM), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.visual_template == "line_circle_oxy_v1"
    elements = {element.id: element for element in result.spec.elements}
    assert {
        "line_d1",
        "line_d2",
        "curve_circle",
        "s_axis_x_arrow",
        "s_axis_y_arrow",
    } <= elements.keys()
    assert isinstance(elements["curve_circle"], PolylineElement)
    first_point = elements["curve_circle"].points[0]
    scale = 220 / 5.7
    assert first_point == (round(400 + 4 * scale, 2), round(300 + 2 * scale, 2))
    assert not any(
        "intersection" in element.id or "center" in element.id
        for element in result.spec.elements
    )
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        make_snapshot(STEM),
        result.problem_data,
        result.requirement,
        result.spec,
        rendered,
    )
    assert all(report.passed for report in reports), reports
