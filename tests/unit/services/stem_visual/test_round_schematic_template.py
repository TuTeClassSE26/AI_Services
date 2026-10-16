"""Round diagrams use curves without control-point dots."""

import pytest
from app.schemas.stem_visual import PolylineElement, VisualPolicy, VisualStatus
from app.services.stem_visual.native_svg import _path_positions
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stem,kind",
    [
        ("Vẽ đường tròn lượng giác và các trục tọa độ.", "unit_circle"),
        ("Cho hình trụ. Vẽ hình minh họa trục và hai đáy.", "cylinder"),
        ("Cho khối nón. Vẽ hình minh họa đường sinh.", "cone"),
        ("Cho mặt cầu tâm O. Vẽ hình minh họa.", "sphere"),
        ("Cho đường tròn tâm O. Vẽ hình minh họa.", "circle"),
    ],
)
async def test_round_diagrams_render_and_verify(stem, kind):
    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.schematic_kind == kind
    assert any(isinstance(e, PolylineElement) for e in result.spec.elements)
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports


def test_native_closed_curve_path_keeps_closing_vertex():
    assert _path_positions("M 1 1 L 2 1 L 2 2 Z", 0, 0) == [
        (1.0, 1.0),
        (2.0, 1.0),
        (2.0, 2.0),
        (1.0, 1.0),
    ]
