"""Coordinate diagrams must bind plotted locations to the source question."""

from dataclasses import replace
from xml.etree import ElementTree

import pytest
from app.schemas.stem_visual import (
    LabelElement,
    PointElement,
    PolylineElement,
    SegmentElement,
    VisualPolicy,
    VisualStatus,
)
from app.services.stem_visual.need_assessor import DefaultNeedAssessor
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.snapshot_adapter import compute_canonical_snapshot_hash
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.templates.coordinate import parse_coordinate_evidence
from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("stem", "template_id"),
    [
        (
            "Trong mặt phẳng Oxy, cho A(1;2), B(4;-1). Vẽ các điểm A, B.",
            "coordinate_plane_v1",
        ),
        (
            "Trong hệ tọa độ Oxy, cho A(1;2), B(4;-1). Vẽ vectơ AB.",
            "vector_coordinate_v1",
        ),
        (
            "Trong không gian Oxyz, cho A(1;2;3), B(4;-1;2). Vẽ A và B.",
            "coordinate_space_v1",
        ),
        (
            "Trên mặt phẳng tọa độ Oxy, máy bay đi từ M(-6;4) đến N(2;-2). Hãy vẽ quỹ đạo của máy bay.",
            "coordinate_motion_v1",
        ),
    ],
)
async def test_coordinate_diagram_passes_full_local_gates(stem, template_id):
    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.visual_template == template_id
    points = {e.id: e for e in result.spec.elements if isinstance(e, PointElement)}
    names = ("M", "N") if template_id == "coordinate_motion_v1" else ("A", "B")
    first, second = names
    assert points[f"p_{first}"].label == first and points[f"p_{second}"].label == second
    assert points[f"p_{first}"].x < points[f"p_{second}"].x
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports


@pytest.mark.parametrize(
    "stem",
    [
        "Trên Oxy, cho A(1;2). Vẽ đồ thị hàm số y=x^3-1.",
        "Trong Oxyz, cho A(1;2;3). Vẽ mặt cầu tâm A.",
    ],
)
def test_point_parser_does_not_claim_other_diagram_types(stem):
    assert (
        parse_coordinate_evidence(stem).match_status == TemplateMatchStatus.UNSUPPORTED
    )


def test_coordinate_motion_visual_request_is_auto_required():
    snapshot = make_snapshot(
        "Trên Oxy, máy bay đi từ M(-6;4) đến N(2;-2). Hãy vẽ quỹ đạo của máy bay."
    )
    result = DefaultNeedAssessor().assess_need(snapshot, policy=VisualPolicy.AUTO)
    assert result.status == VisualStatus.PENDING
    assert result.is_required


@pytest.mark.asyncio
async def test_dot_product_question_draws_both_given_vectors_without_answer():
    stem = (
        r"Trong mặt phẳng tọa độ Oxy, cho A(1;2), B(5;4), C(3;-1). "
        r"Hãy tính \overrightarrow{AB} \cdot \overrightarrow{AC}."
    )
    evidence = parse_coordinate_evidence(stem)
    assert evidence.vectors == (("A", "B"), ("A", "C"))
    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    segments = {e.id for e in result.spec.elements if isinstance(e, SegmentElement)}
    assert {"s_AB", "s_AC"} <= segments
    assert not any(identifier.startswith("s_arrow_") for identifier in segments)
    vectors = {e.id: e for e in result.spec.elements if isinstance(e, SegmentElement)}
    assert vectors["s_AB"].arrow_end and vectors["s_AC"].arrow_end
    assert vectors["s_axis_x"].arrow_end and vectors["s_axis_y"].arrow_end
    assert not any(
        e.visible
        for e in result.spec.elements
        if isinstance(e, PointElement) and e.id.startswith("p_axis_")
    )
    guides = {e.id: e for e in result.spec.elements if isinstance(e, PolylineElement)}
    labels = {e.id: e for e in result.spec.elements if isinstance(e, LabelElement)}
    assert labels["coord_origin"].text == "O"
    assert {
        key: labels[key].text
        for key in (
            "coord_x_A",
            "coord_x_B",
            "coord_x_C",
            "coord_y_A",
            "coord_y_B",
            "coord_y_C",
        )
    } == {
        "coord_x_A": "1",
        "coord_x_B": "5",
        "coord_x_C": "3",
        "coord_y_A": "2",
        "coord_y_B": "4",
        "coord_y_C": "-1",
    }
    assert (
        labels["coord_x_C"].y < 300.0
    )  # C is below the axis; its guide occupies the lower side.
    for point in ("A", "B", "C"):
        assert guides[f"guide_{point}_x"].style == "dashed"
        assert guides[f"guide_{point}_y"].style == "dashed"
        assert guides[f"guide_{point}_x"].points[1][1] == 300.0
        assert guides[f"guide_{point}_y"].points[1][0] == 400.0
    ids = [e.id for e in result.spec.elements]
    assert len(ids) == len(set(ids))
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    assert rendered.output_bytes.count(b'marker-end="url(#vector-arrow)"') == 4
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports
    without_arrow = replace(
        rendered,
        output_bytes=rendered.output_bytes.replace(
            b' marker-end="url(#vector-arrow)"', b""
        ),
    )
    assert not all(
        report.passed
        for report in StrictTriangleSvgVerifier().verify_output(
            snapshot,
            result.problem_data,
            result.requirement,
            result.spec,
            without_arrow,
        )
    )


@pytest.mark.asyncio
async def test_figure_data_points_draw_vector_requested_only_in_student_stem():
    snapshot = make_snapshot(
        r"Quan sát hình vẽ bên, hãy xác định tọa độ của vectơ \overrightarrow{AB}."
    ).model_copy(
        update={
            "figure_source": "Trong mặt phẳng Oxy, cho các điểm A(2;1), B(6;4), C(3;-2).",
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
    segments = {e.id: e for e in result.spec.elements if isinstance(e, SegmentElement)}
    assert segments["s_AB"].arrow_end
    assert "s_AC" not in segments
    points = {e.id: e for e in result.spec.elements if isinstance(e, PointElement)}
    labels = {e.id: e for e in result.spec.elements if isinstance(e, LabelElement)}
    assert points["p_axis_x_pos"].label is None
    assert points["p_axis_y_pos"].label is None
    assert labels["axis_label_x"].x > points["p_axis_x_pos"].x + 8
    assert labels["axis_label_y"].y < points["p_axis_y_pos"].y - 8
    rendered = TikzSvgRenderer().render(result.spec)
    assert rendered.is_successful
    svg = ElementTree.fromstring(rendered.output_bytes)
    a_label = next(element for element in svg.iter() if element.get("id") == "lbl_p_A")
    assert float(a_label.get("x")) < points["p_A"].x
    assert float(a_label.get("y")) < points["p_A"].y
    assert all(
        report.passed
        for report in StrictTriangleSvgVerifier().verify_output(
            snapshot, result.problem_data, result.requirement, result.spec, rendered
        )
    )


@pytest.mark.asyncio
async def test_repeated_axis_values_get_one_label_each():
    snapshot = make_snapshot("Trên Oxy, cho A(1;2), B(1;4), C(3;2). Vẽ các điểm.")
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    labels = [e for e in result.spec.elements if isinstance(e, LabelElement)]
    assert [e.text for e in labels if e.id.startswith("coord_x_")] == ["1", "3"]
    assert [e.text for e in labels if e.id.startswith("coord_y_")] == ["2", "4"]


@pytest.mark.asyncio
async def test_shared_x_guide_on_both_sides_moves_axis_label_off_the_guide():
    snapshot = make_snapshot("Trên Oxy, cho A(1;2), B(1;-2). Vẽ các điểm.")
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    elements = {e.id: e for e in result.spec.elements}
    label = elements["coord_x_A"]
    assert abs(label.x - elements["p_A"].x) >= 14.0
