"""Illustrative schematics never invent measurements from an under-specified stem."""

import pytest
from app.schemas.stem_visual import VisualPolicy, VisualStatus
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("stem", "kind"),
    [
        ("Cho hình thang ABCD. Vẽ hình minh họa.", "trapezoid"),
        ("Minh họa quy tắc hình bình hành để cộng hai vectơ.", "vector_parallelogram"),
        ("Một chiếc thang tựa tường. Vẽ sơ đồ để tính chiều dài thang.", "ladder"),
        ("Một cột điện có bóng đổ. Vẽ sơ đồ đo chiều cao.", "shadow"),
    ],
)
async def test_schematic_runs_through_renderer(stem, kind):
    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.schematic_kind == kind
    assert not any(
        getattr(e, "label", "") and any(c.isdigit() for c in e.label)
        for e in result.spec.elements
    )
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports
