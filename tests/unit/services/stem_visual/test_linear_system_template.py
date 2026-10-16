"""Two half-planes render their intersection and boundary styles."""

import pytest
from app.schemas.stem_visual import PolylineElement, VisualPolicy, VisualStatus
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)


@pytest.mark.asyncio
async def test_linear_system_intersection_passes_render_gates():
    snapshot = make_snapshot(
        "Biểu diễn miền nghiệm của hệ bất phương trình x + y ≤ 3; x - y > 0 trên Oxy."
    )
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.visual_template == "linear_system_v1"
    curves = {e.id: e for e in result.spec.elements if isinstance(e, PolylineElement)}
    assert curves["curve_boundary_0"].style == "solid"
    assert curves["curve_boundary_1"].style == "dashed"
    assert any(key.startswith("curve_hatch_") for key in curves)
    for key, hatch in curves.items():
        if key.startswith("curve_hatch_"):
            for px, py in hatch.points:
                x, y = (px - 400) / 48, (300 - py) / 48
                assert x + y <= 3 and x - y > 0
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports
