"""Common graphs use bounded expression evaluation and verified sampled curves."""

import pytest
from app.schemas.stem_visual import PolylineElement, VisualPolicy, VisualStatus
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.templates.extended_graph import (
    evaluate_graph_expression,
    parse_extended_graph_evidence,
)
from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stem",
    [
        "Cho hàm số y = x^3 - 3x + 2. Hãy vẽ đồ thị.",
        "Vẽ đồ thị y = x^4 - 5x^2 + 4.",
        "Vẽ đồ thị y = (x+1)/(x-2).",
        "Vẽ đồ thị y = |x-1|.",
        "Vẽ đồ thị y = sqrt(x).",
        "Vẽ đồ thị y = 2^x.",
        "Vẽ đồ thị y = log_2(x).",
        "Vẽ đồ thị y = sin(x).",
    ],
)
async def test_extended_graph_renders_and_verifies(stem):
    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.visual_template == "extended_graph_v1"
    assert any(
        isinstance(e, PolylineElement) and e.id.startswith("curve_graph_")
        for e in result.spec.elements
    )
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os').system('id')",
        "x.__class__",
        "2^1000",
        "eval(x)",
    ],
)
def test_unsafe_or_excessive_expression_is_rejected(expression):
    evidence = parse_extended_graph_evidence(f"Vẽ đồ thị y = {expression}.")
    assert evidence.match_status == TemplateMatchStatus.UNSUPPORTED


def test_sample_values_and_undefined_points():
    assert evaluate_graph_expression("x**3-3*x+2", 0) == 2
    assert evaluate_graph_expression("x**3-3*x+2", 1) == 0
    assert evaluate_graph_expression("(x+1)/(x-2)", 2) is None
    assert evaluate_graph_expression("sqrt(x)", -1) is None
    assert evaluate_graph_expression("log(x,2)", 1) == 0
