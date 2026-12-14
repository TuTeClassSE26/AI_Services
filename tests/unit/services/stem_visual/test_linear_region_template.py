"""A linear half-plane uses the inequality's actual boundary and side."""

import pytest
from app.schemas.stem_visual import SegmentElement, VisualPolicy, VisualStatus
from app.services.stem_visual.native_svg_renderer import NativeSvgRenderer
from app.services.stem_visual.need_assessor import DefaultNeedAssessor
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("stem", "style"),
    [
        (
            "Biểu diễn miền nghiệm bất phương trình 2x + 3y ≤ 6 trên mặt phẳng Oxy.",
            "solid",
        ),
        (
            "Biểu diễn miền nghiệm bất phương trình 2x + 3y < 6 trên mặt phẳng Oxy.",
            "dashed",
        ),
    ],
)
async def test_linear_region_rendered_and_verified(stem, style):
    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.visual_template == "linear_region_v1"
    boundary = next(
        e
        for e in result.spec.elements
        if isinstance(e, SegmentElement) and e.id == "s_boundary"
    )
    assert boundary.style == style
    rendered = NativeSvgRenderer().render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports


def test_region_the_student_must_draw_is_not_shown_automatically():
    snapshot = make_snapshot(
        "Biểu diễn miền nghiệm bất phương trình 2x + 3y ≤ 6 trên Oxy."
    )
    result = DefaultNeedAssessor().assess_need(snapshot, policy=VisualPolicy.AUTO)
    assert result.status == VisualStatus.NOT_REQUIRED
    assert result.detail_code == "VISUAL_IS_ANSWER"


def test_teacher_can_still_request_the_drawn_region():
    snapshot = make_snapshot(
        "Biểu diễn miền nghiệm bất phương trình 2x + 3y ≤ 6 trên Oxy."
    )
    result = DefaultNeedAssessor().assess_need(snapshot, policy=VisualPolicy.REQUIRED)
    assert result.status == VisualStatus.PENDING
    assert result.is_required
