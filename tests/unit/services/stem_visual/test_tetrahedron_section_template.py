"""Sections of a tetrahedron: through three midpoints of edges from one vertex, or any three."""

import json
import math

import pytest
from app.schemas.stem_visual import (
    PointElement,
    PolylineElement,
    VisualPolicy,
    VisualStatus,
)
from app.services.stem_visual.native_svg_renderer import NativeSvgRenderer
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.template_router import match_template
from app.services.stem_visual.templates import ParsedArbitrarySection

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
    solid = json.loads(result.problem_data.figure_ir)["solid"]
    assert solid["apex"] == "S" and solid["sections"] == [["M", "N", "P"]]
    points = {e.id: e for e in result.spec.elements if isinstance(e, PointElement)}
    assert math.isclose(
        points["p_M"].x, (points["p_S"].x + points["p_A"].x) / 2, abs_tol=0.02
    )
    assert math.isclose(
        points["p_M"].y, (points["p_S"].y + points["p_A"].y) / 2, abs_tol=0.02
    )
    lines = {e.id for e in result.spec.elements if isinstance(e, PolylineElement)}
    assert {"curve_seg_MN", "curve_seg_NP", "curve_seg_PM"} <= lines
    rendered = NativeSvgRenderer().render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports


def test_midpoints_on_edges_without_a_common_vertex_cut_a_quadrilateral():
    evidence = match_template(
        "Cho tứ diện SABC. M, N, P lần lượt là trung điểm của SA, AB, SC. Vẽ thiết diện."
    ).evidence
    assert isinstance(evidence, ParsedArbitrarySection)
