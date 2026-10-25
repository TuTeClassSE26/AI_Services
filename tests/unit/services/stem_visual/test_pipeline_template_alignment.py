"""Regression checks across extraction, requirements, and visual spec generation."""

import pytest
from app.schemas.stem_visual import (
    LabelElement,
    PointElement,
    VisualPolicy,
    VisualStatus,
)
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.snapshot_adapter import compute_canonical_snapshot_hash
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stem",
    [
        "Cho hình chóp S.ABCD có đáy ABCD là hình vuông cạnh AB = 4 cm, SA vuông góc với đáy và SA = 3 cm. Tính SC.",
        "Cho parabol (P): y = x^2 - 4x + 3. Tìm tọa độ đỉnh I của parabol.",
        "Cho hàm số y = x^2 - 2x + 1 có bảng biến thiên. Xác định khoảng đồng biến.",
    ],
)
async def test_existing_templates_reach_validated_spec(stem):
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(stem), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, result.findings


@pytest.mark.asyncio
async def test_graph_samples_use_question_coefficients():
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(
            "Cho parabol (P): y = x^2 - 4x + 3. Tìm tọa độ đỉnh I của parabol."
        ),
        policy=VisualPolicy.REQUIRED,
    )
    assert result.spec is not None
    points = {e.id: e for e in result.spec.elements if isinstance(e, PointElement)}
    assert points["p_I"].x > points["p_O"].x
    assert points["p_I"].y > points["p_O"].y  # f(2) = -1
    assert 0 <= points["p_I"].x <= 800
    assert 0 <= points["p_I"].y <= 600


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stem",
    [
        "Cho parabol (P): y = x^2 - 6x + 5. Tìm tọa độ đỉnh I của parabol.",
        "Cho parabol (P): y = 2x^2 - 6x + 1. Tìm tọa độ đỉnh I của parabol.",
    ],
)
async def test_deep_vertex_parabola_stays_inside_viewport(stem: str) -> None:
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(stem), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.error_code,
        result.detail_code,
        result.findings,
    )
    points = {e.id: e for e in result.spec.elements if isinstance(e, PointElement)}
    assert 0 <= points["p_I"].x <= 800
    assert 0 <= points["p_I"].y <= 600
    assert 0 <= points["p_O"].x <= 800
    assert 0 <= points["p_O"].y <= 600


@pytest.mark.asyncio
async def test_hidden_figure_source_parabola_stays_inside_viewport() -> None:
    draft = make_snapshot(
        "Quan sát hình vẽ bên là đồ thị của một parabol. "
        "Hãy chọn khẳng định đúng về tính đơn điệu của hàm số đã cho."
    )
    snapshot = draft.model_copy(
        update={
            "figure_source": "Cho parabol (P): y = x^2 - 6x + 5.",
            "visual_role": "data",
        }
    )
    snapshot = snapshot.model_copy(
        update={"snapshot_hash": compute_canonical_snapshot_hash(snapshot)}
    )
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    points = {e.id: e for e in result.spec.elements if isinstance(e, PointElement)}
    assert 0 <= points["p_I"].x <= 800
    assert 0 <= points["p_I"].y <= 600


@pytest.mark.asyncio
async def test_variation_table_uses_question_critical_values():
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(
            "Cho hàm số y = x^2 - 2x + 1 có bảng biến thiên. Xác định khoảng đồng biến."
        ),
        policy=VisualPolicy.REQUIRED,
    )
    assert result.spec is not None
    points = {e.id: e for e in result.spec.elements if isinstance(e, PointElement)}
    assert points["p_x_0"].label == "1"
    labels = {e.id: e for e in result.spec.elements if isinstance(e, LabelElement)}
    assert labels["lbl_extremum"].text == "0"
    assert (
        points["p_arr_d_end"].x < labels["lbl_extremum"].x < points["p_arr_u_start"].x
    )
    assert (
        labels["lbl_extremum"].y == points["p_arr_d_end"].y == points["p_arr_u_start"].y
    )


@pytest.mark.asyncio
async def test_true_false_parabola_variation_table_has_no_anchor_dots():
    stem = (
        "Xét hàm số y = -2x^2 + 4x + 1. Hãy xác định tính đúng sai của các mệnh đề "
        "sau về khoảng đồng biến, nghịch biến và đỉnh của đồ thị parabol."
    )
    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.domain == "math.variation_table"
    points = {e.id: e for e in result.spec.elements if isinstance(e, PointElement)}
    labels = {e.id: e for e in result.spec.elements if isinstance(e, LabelElement)}
    assert labels["lbl_extremum"].text == "3"
    assert (
        points["p_arr_d_end"].x < labels["lbl_extremum"].x < points["p_arr_u_start"].x
    )
    assert (
        labels["lbl_extremum"].y == points["p_arr_d_end"].y == points["p_arr_u_start"].y
    )
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    assert b"<circle" not in rendered.output_bytes
    assert rendered.output_bytes.count(b'marker-end="url(#vector-arrow)"') == 2
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stem",
    [
        "Cho hình chóp S.ABCD có đáy ABCD là hình vuông cạnh AB = 4 cm, SA vuông góc với đáy và SA = 3 cm. Tính SC.",
        "Cho parabol (P): y = x^2 - 4x + 3. Tìm tọa độ đỉnh I của parabol.",
        "Cho hàm số y = x^2 - 2x + 1 có bảng biến thiên. Xác định khoảng đồng biến.",
    ],
)
async def test_templates_pass_production_renderer_and_svg_gates(stem):
    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.spec and result.problem_data and result.requirement
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports
