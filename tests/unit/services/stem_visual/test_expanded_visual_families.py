"""Explicit trigonometry, number line, and pyramid relation diagrams."""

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
    "stem,template",
    [
        (
            "Trên đường tròn lượng giác, cho góc 30°. Biểu diễn điểm M.",
            "round_schematic_v1",
        ),
        (r"Trên đường tròn lượng giác, cho góc \frac{\pi}{3}.", "round_schematic_v1"),
        (
            "Trên đường tròn lượng giác tâm O, có điểm A(1; 0). Biểu diễn các góc π/3, 5π/6 và -π/4.",
            "round_schematic_v1",
        ),
        (
            "Cho phương trình sin(x) = 1/2. Biểu diễn các điểm M, N trên đường tròn lượng giác.",
            "round_schematic_v1",
        ),
        ("Vẽ đồ thị y = tan(x).", "extended_graph_v1"),
        ("Vẽ đồ thị y = cot(x).", "extended_graph_v1"),
        ("Biểu diễn khoảng [-2;3) trên trục số.", "number_line_v1"),
        ("Biểu diễn các số -2; 0; 3 trên trục số.", "number_line_v1"),
        (
            "Cho dãy số u_n = 1/n. Biểu diễn các số hạng đầu trên trục số.",
            "number_line_v1",
        ),
        (
            "Cho hai tập hợp A = [-2; 3) và B = (1; 5]. Biểu diễn A, B trên trục số; xác định A giao B.",
            "number_line_v1",
        ),
        (
            "Cho dãy số (u_n) xác định bởi u_n = 1 + 1/n với n ≥ 1. Biểu diễn các điểm M_n(n; u_n) với n = 1, 2, 3, 4, 5 trên hệ trục tọa độ Oxy.",
            "number_line_v1",
        ),
        (
            "Cho hàm số y = x² - 2x + 1 có đồ thị (P). Vẽ đồ thị và viết phương trình tiếp tuyến tại A(2; 1).",
            "function_graph_v1",
        ),
        (
            "Cho hàm số y = (2x + 1)/(x - 1) có đồ thị (C). Vẽ đồ thị và tìm các đường tiệm cận.",
            "extended_graph_v1",
        ),
        (
            "Cho hình chóp S.ABCD có đáy ABCD là hình bình hành. "
            "Gọi M, N lần lượt là trung điểm của các cạnh SA và SB. "
            "Chứng minh MN song song với AB và mặt phẳng (ABCD).",
            "pyramid_relations_v1",
        ),
        (
            "Cho hình chóp S.ABC có đáy ABC là tam giác vuông tại A "
            "và SA vuông góc với mặt phẳng (ABC). "
            "Chứng minh BC vuông góc với mặt phẳng (SAB).",
            "pyramid_relations_v1",
        ),
        (
            "Cho hình chóp S.ABC có SA vuông góc với mặt phẳng (ABC), "
            "tam giác ABC vuông tại A. Biết SA = 3 cm, AB = 4 cm. "
            "Xác định hình chiếu của SB lên (ABC) và tính góc giữa SB và (ABC).",
            "pyramid_relations_v1",
        ),
    ],
)
async def test_explicit_visual_family_renders_and_verifies(stem, template):
    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.visual_template == template
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports


@pytest.mark.asyncio
async def test_pyramid_diagram_only_labels_given_lengths():
    stem = (
        "Cho hình chóp S.ABC có SA vuông góc với mặt phẳng (ABC), "
        "tam giác ABC vuông tại A. Biết SA = 3 cm, AB = 4 cm. "
        "Tính góc giữa SB và (ABC)."
    )
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(stem), policy=VisualPolicy.REQUIRED
    )
    elements = {element.id: element for element in result.spec.elements}
    assert elements["s_SA"].label == "3 cm"
    assert elements["s_AB"].label == "4 cm"
    assert {"ram_RA_A", "s_SA", "s_AB"} <= elements.keys()
    assert all(
        "45" not in (element.label or "")
        for element in result.spec.elements
        if hasattr(element, "label")
    )


@pytest.mark.asyncio
async def test_spatial_claims_are_not_treated_as_given_right_angles():
    stem = (
        "Cho hình chóp S.ABC có SA vuông góc với mặt phẳng (ABC). "
        "Chứng minh tam giác ABC vuông tại A."
    )
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(stem), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert "ram_RA_A" not in {element.id for element in result.spec.elements}


@pytest.mark.asyncio
async def test_multiple_given_angles_and_intervals_do_not_show_requested_results():
    angles = await StemVisualPipeline().run_pipeline(
        make_snapshot(
            "Trên đường tròn lượng giác, biểu diễn các góc π/3, 5π/6 và -π/4."
        ),
        policy=VisualPolicy.REQUIRED,
    )
    assert angles.problem_data.unit_circle_angle == (60.0, 150.0, -45.0)
    assert {"p_angle_0", "p_angle_1", "p_angle_2"} <= {
        e.id for e in angles.spec.elements
    }
    labels = {e.id: e.text for e in angles.spec.elements if hasattr(e, "text")}
    assert [labels[f"lbl_given_angle_{index}"] for index in range(3)] == [
        "π/3",
        "5π/6",
        "-π/4",
    ]
    assert {"lbl_axis_x", "lbl_axis_y", "lbl_unit_pi"} <= labels.keys()
    assert labels["lbl_axis_x"] == "cos"
    assert labels["lbl_axis_y"] == "sin"

    intervals = await StemVisualPipeline().run_pipeline(
        make_snapshot(
            "Cho A = [-2; 3) và B = (1; 5]. Biểu diễn A, B trên trục số rồi tìm A ∩ B."
        ),
        policy=VisualPolicy.REQUIRED,
    )
    assert intervals.problem_data.number_line_data == (
        "intervals",
        (-2.0, 3.0, 1.0, 5.0),
        (True, False, False, True),
    )
    assert "curve_interval_0" in {e.id for e in intervals.spec.elements}
    assert "curve_interval_1" in {e.id for e in intervals.spec.elements}


@pytest.mark.asyncio
async def test_parabola_with_tangent_and_given_line_uses_all_question_data():
    stem = (
        "Cho hàm số y = x² - 2x + 1 có đồ thị (P). "
        "a) Vẽ đồ thị (P) trên hệ trục tọa độ Oxy. "
        "b) Viết phương trình tiếp tuyến của (P) tại điểm A(2; 1). "
        "c) Xác định giao điểm của (P) với đường thẳng d: y = x + 1."
    )
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(stem), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.function_coefficients == (1.0, -2.0, 1.0)
    assert result.problem_data.graph_given_point == (2.0, 1.0)
    assert result.problem_data.graph_given_line == (1.0, 1.0)
    ids = {element.id for element in result.spec.elements}
    assert {
        "curve_parabola",
        "curve_given_line",
        "curve_tangent",
        "p_A",
        "p_intersection_1",
        "p_intersection_2",
    } <= ids
    assert not any(item.startswith("p_curve_") for item in ids)


@pytest.mark.asyncio
async def test_rational_graph_draws_dashed_asymptotes_and_axis_intercepts():
    stem = (
        "Cho hàm số y = (2x + 1)/(x - 1) có đồ thị (C). "
        "a) Tìm các đường tiệm cận đứng và tiệm cận ngang của đồ thị (C). "
        "b) Xác định giao điểm của (C) với hai trục tọa độ. "
        "c) Vẽ đồ thị (C) và các đường tiệm cận trên cùng hệ trục tọa độ Oxy."
    )
    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.graph_rational_coefficients == (2.0, 1.0, 1.0, -1.0)
    elements = {element.id: element for element in result.spec.elements}
    assert elements["curve_asymptote_vertical"].style == "dashed"
    assert elements["curve_asymptote_horizontal"].style == "dashed"
    assert elements["p_x_intercept"].x == pytest.approx(374.0)
    assert elements["p_x_intercept"].y == pytest.approx(300.0)
    assert elements["p_y_intercept"].x == pytest.approx(400.0)
    assert elements["p_y_intercept"].y == pytest.approx(351.25)
    assert sum(item.startswith("curve_graph_") for item in elements) == 2
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports
