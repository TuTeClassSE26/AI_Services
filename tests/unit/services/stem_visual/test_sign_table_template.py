"""Quadratic sign tables reflect discriminant and leading coefficient."""

import pytest
from app.schemas.stem_visual import (
    LabelElement,
    PointElement,
    PolylineElement,
    SegmentElement,
    VisualPolicy,
    VisualStatus,
)
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stem,expected",
    [
        ("Cho hàm số y = x^2 - 5x + 6. Vẽ bảng xét dấu.", ("2", "3", "-")),
        ("Cho hàm số y = -x^2 + 2x - 1. Vẽ bảng xét dấu.", ("1", None, None)),
        ("Cho hàm số y = x^2 + 1. Vẽ bảng xét dấu.", (None, None, None)),
    ],
)
async def test_sign_table_renders_correct_roots_and_signs(stem, expected):
    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.visual_template == "quadratic_sign_table_v1"
    labels = {
        e.id: e.label for e in result.spec.elements if isinstance(e, PointElement)
    }
    first, second, middle = expected
    if second:
        assert labels["p_root_1"] == first and labels["p_root_2"] == second
        assert labels["p_sign_middle"] == middle
    elif first:
        assert labels["p_root"] == first
        assert labels["p_sign_left"] == "-" and labels["p_sign_right"] == "-"
    else:
        assert labels["p_sign_all"] == "+"
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports


@pytest.mark.asyncio
async def test_quadratic_graph_and_sign_lines_keep_unsolved_boundaries_symbolic():
    stem = (
        "Cho tam thức bậc hai f(x) = 2x^2 - 8x + 5. Không giải phương trình "
        "f(x) = 0 ngay từ đầu, hãy xác định trục đối xứng của đồ thị hàm số "
        "y = f(x), suy ra vị trí đỉnh parabol, rồi xét dấu của tam thức f(x). "
        "Hãy nêu rõ các khoảng mà f(x) > 0, f(x) < 0, các điểm mà f(x) = 0, "
        "đồng thời chỉ ra đường biên của miền nghiệm trên trục số và cho biết "
        "có lấy đường biên hay không đối với từng bất đẳng thức."
    )
    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.sign_graph_requested
    assert result.problem_data.sign_number_line_requested
    elements = {e.id: e for e in result.spec.elements}
    assert isinstance(elements["curve_parabola"], PolylineElement)
    assert elements["curve_symmetry"].style == "dashed"
    assert isinstance(elements["p_graph_vertex"], PointElement)
    assert isinstance(elements["p_graph_root_1"], PointElement)
    assert isinstance(elements["p_graph_root_2"], PointElement)
    assert all(
        isinstance(elements[f"s_number_{i}"], SegmentElement)
        and elements[f"s_number_{i}"].arrow_end
        for i in (1, 2, 3)
    )
    assert isinstance(elements["curve_number_1_boundary_1"], PolylineElement)
    assert isinstance(elements["curve_number_2_boundary_2"], PolylineElement)
    assert isinstance(elements["p_number_3_boundary_1"], PointElement)
    labels = [e.text for e in result.spec.elements if isinstance(e, LabelElement)]
    assert "f(x)>0" in labels and "f(x)<0" in labels and "f(x)=0" in labels
    assert "0.78" not in labels and "3.22" not in labels
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports
