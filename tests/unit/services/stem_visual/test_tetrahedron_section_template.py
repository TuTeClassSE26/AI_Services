"""Three apex-edge midpoints form an exact triangular tetrahedron section."""

import pytest
from app.schemas.stem_visual import (
    PointElement,
    SegmentElement,
    VisualPolicy,
    VisualStatus,
)
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus
from app.services.stem_visual.templates.section_tetrahedron import (
    parse_tetrahedron_section_evidence,
)
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)


@pytest.mark.asyncio
async def test_midpoint_section_is_drawn_and_verified():
    snapshot = make_snapshot(
        "Cho tứ diện SABC. M, N, P lần lượt là trung điểm của SA, SB, SC. "
        "Vẽ thiết diện của mặt phẳng qua MNP."
    )
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.visual_template == "tetrahedron_section_v1"
    points = {e.id: e for e in result.spec.elements if isinstance(e, PointElement)}
    assert points["p_M"].x == (points["p_S"].x + points["p_A"].x) / 2
    assert points["p_M"].y == (points["p_S"].y + points["p_A"].y) / 2
    segments = {e.id: e for e in result.spec.elements if isinstance(e, SegmentElement)}
    assert {"s_MN", "s_NP", "s_PM"} <= segments.keys()
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports


def test_inconsistent_midpoint_edge_is_not_claimed():
    evidence = parse_tetrahedron_section_evidence(
        "Cho tứ diện SABC. M, N, P lần lượt là trung điểm của SA, AB, SC. Vẽ thiết diện."
    )
    assert evidence.match_status == TemplateMatchStatus.AMBIGUOUS
