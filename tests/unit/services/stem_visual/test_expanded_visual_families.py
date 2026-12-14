"""Explicit trigonometry, number line, and pyramid relation diagrams."""

import json
import re

import pytest
from app.schemas.stem_visual import VisualPolicy, VisualStatus
from app.services.stem_visual.native_svg_renderer import NativeSvgRenderer
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.problem_extractor import RuleBasedProblemExtractor
from app.services.stem_visual.snapshot_adapter import compute_canonical_snapshot_hash
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.templates.number_line import parse_number_line_evidence
from app.services.stem_visual.templates.venn import parse_venn_evidence
from app.services.stem_visual.templates.venn_cardinality import (
    parse_venn_cardinality_evidence,
)

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)


@pytest.mark.parametrize(
    "expression,expected",
    [
        ("A∩B", ((1.0, 3.0, False, False),)),
        ("A∪B", ((-2.0, 5.0, True, True),)),
        ("A-B", ((-2.0, 1.0, True, True),)),
        (
            "A^c",
            ((float("-inf"), -2.0, False, False), (3.0, float("inf"), True, False)),
        ),
    ],
)
def test_number_line_set_operations(expression, expected):
    evidence = parse_number_line_evidence(
        f"Cho A = [-2; 3), B = (1; 5]. Biểu diễn {expression} trên trục số."
    )
    assert evidence.result == expected


@pytest.mark.asyncio
async def test_catalog_three_intervals_draw_givens_without_requested_result():
    """The L3 set-operation oracle must not become a student-facing fourth row."""
    stem = (
        r"Cho $A=(-\infty,2]$, $B=(-1,5)$, $C=[3,+\infty)$. "
        r"Biểu diễn và xác định $(A\cup B)\setminus C$."
    )
    evidence = parse_number_line_evidence(stem)
    assert evidence.match_status.value == "SUPPORTED"
    assert evidence.mode == "intervals"
    assert evidence.values == (float("-inf"), 2.0, -1.0, 5.0, 3.0, float("inf"))
    assert evidence.closed == (False, True, False, False, True, False)
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(stem),
        policy=VisualPolicy.REQUIRED,
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert (
        len(
            [
                item
                for item in result.spec.elements
                if re.fullmatch(r"curve_interval_\d+", item.id)
            ]
        )
        == 3
    )
    assert result.problem_data.number_line_result == ()


def test_venn_complement_region_is_preserved():
    evidence = parse_venn_evidence("Sơ đồ Venn gồm 3 tập hợp A, B, C; tô vùng A^c.")
    assert evidence.region == "A^C"


@pytest.mark.asyncio
async def test_number_line_does_not_draw_requested_set_result():
    snapshot = make_snapshot(
        "Cho A = [-2; 3), B = (1; 5]. Tìm A∩B và biểu diễn trên trục số."
    )
    extracted = await RuleBasedProblemExtractor().extract_problem_data(snapshot)
    assert extracted.is_successful
    assert extracted.candidate_data.number_line_operation == ""
    assert extracted.candidate_data.number_line_result == ()


@pytest.mark.asyncio
async def test_venn_does_not_shade_requested_answer():
    snapshot = make_snapshot("Sơ đồ Venn gồm 2 tập hợp A, B; tô vùng A∩B.")
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert not any(
        element.id.startswith("venn_shade_") for element in result.spec.elements
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "figure_source,expected_prefix",
    [
        (
            "Cho A = [-2; 3), B = (1; 5]. Biểu diễn A∩B trên trục số.",
            "curve_interval_2",
        ),
        ("Sơ đồ Venn gồm 2 tập hợp A, B; tô vùng A∩B.", "venn_shade_"),
    ],
)
async def test_given_figure_data_may_show_its_region(figure_source, expected_prefix):
    draft = make_snapshot("Quan sát hình bên và xác định tập hợp được biểu diễn.")
    draft = draft.model_copy(
        update={"visual_role": "data", "figure_source": figure_source}
    )
    snapshot = draft.model_copy(
        update={"snapshot_hash": compute_canonical_snapshot_hash(draft)}
    )
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert any(
        element.id.startswith(expected_prefix) for element in result.spec.elements
    )


@pytest.mark.asyncio
async def test_venn_cardinality_renders_only_given_counts():
    stem = (
        "Trong một lớp học, gọi A là tập hợp học sinh tham gia câu lạc bộ cờ vua, "
        "B là tập hợp học sinh tham gia câu lạc bộ bóng rổ, và U là toàn bộ học sinh. "
        "Biết rằng lớp có 42 học sinh, trong đó có 23 học sinh thuộc A, "
        "19 học sinh thuộc B, và 8 học sinh tham gia cả hai câu lạc bộ. "
        "Hãy tính số phần tử của A∪B, A\\B, B\\A và U\\(A∪B); "
        "mô tả cách biểu diễn trên sơ đồ Venn."
    )
    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.visual_template == "venn_cardinality_v1"
    labels = {
        element.text for element in result.spec.elements if hasattr(element, "text")
    }
    assert {"U = 42", "A = 23", "B = 19", "both = 8"} <= labels
    assert not {"15", "11", "34"} & labels
    assert not any(
        element.id.startswith("venn_shade_") for element in result.spec.elements
    )
    rendered = NativeSvgRenderer().render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    assert rendered.renderer_engine == "native_svg"
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports


def test_venn_cardinality_rejects_inconsistent_counts():
    evidence = parse_venn_cardinality_evidence(
        "Sơ đồ Venn: |U|=30, |A|=23, |B|=19, |A∩B|=8."
    )
    assert evidence.match_status.value == "UNSUPPORTED"


def test_venn_cardinality_accepts_formal_figure_source():
    evidence = parse_venn_cardinality_evidence(
        "Sơ đồ Venn hai tập hợp: |U|=42, |A|=23, |B|=19, |A∩B|=8."
    )
    assert evidence.match_status.value == "SUPPORTED"
    assert evidence.counts == (42, 23, 19, 8)


@pytest.mark.parametrize(
    "source",
    [
        "Sơ đồ Venn: |U|=42, |A|=23, |B|=19.",
        "Sơ đồ Venn: |U|=42, |A|=23, |A|=24, |B|=19, |A∩B|=8.",
        "Sơ đồ Venn: |U|=42, |A|=23, |B|=19, |A∩B|=8, |A∩B|=9.",
    ],
)
def test_venn_cardinality_rejects_missing_or_repeated_facts(source):
    assert parse_venn_cardinality_evidence(source).match_status.value == "UNSUPPORTED"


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
        ("Biểu diễn khoảng (-∞; 3] trên trục số.", "number_line_v1"),
        (
            "Biểu diễn các khoảng [-2; 3), [1; 5], (5; +∞) trên trục số.",
            "number_line_v1",
        ),
        ("Cho A = [-2; 3), B = (1; 5]. Biểu diễn A∩B trên trục số.", "number_line_v1"),
        ("Cho A = [-2; 3), B = (1; 5]. Biểu diễn A∪B trên trục số.", "number_line_v1"),
        ("Cho A = [-2; 3), B = (1; 5]. Biểu diễn A-B trên trục số.", "number_line_v1"),
        ("Cho A = [-2; 3), B = (1; 5]. Biểu diễn A^c trên trục số.", "number_line_v1"),
        ("Sơ đồ Venn gồm 2 tập hợp A, B; tô vùng A∩B.", "venn_diagram_v1"),
        ("Sơ đồ Venn gồm 3 tập hợp A, B, C; tô vùng A-B.", "venn_diagram_v1"),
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
            "solid_v2",
        ),
        (
            "Cho hình chóp S.ABC có đáy ABC là tam giác vuông tại A "
            "và SA vuông góc với mặt phẳng (ABC). "
            "Chứng minh BC vuông góc với mặt phẳng (SAB).",
            "solid_v2",
        ),
        (
            "Cho hình chóp S.ABC có SA vuông góc với mặt phẳng (ABC), "
            "tam giác ABC vuông tại A. Biết SA = 3 cm, AB = 4 cm. "
            "Xác định hình chiếu của SB lên (ABC) và tính góc giữa SB và (ABC).",
            "solid_v2",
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
    rendered = NativeSvgRenderer().render(result.spec)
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
    labels = [e.text for e in result.spec.elements if e.id.startswith("lbl_dim")]
    assert sorted(labels) == ["3 cm", "4 cm"]
    # SA ⊥ (ABC) and the right corner at A are marked.
    assert any(e.id.startswith("curve_right_A") for e in result.spec.elements)
    assert all(
        "45"
        not in (getattr(element, "label", None) or getattr(element, "text", None) or "")
        for element in result.spec.elements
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
    solid = json.loads(result.problem_data.figure_ir)["solid"]
    # SA ⊥ (ABC) is given (marked at A towards S); "ABC vuông tại A" is to be proved.
    assert solid.get("right_at") is None and solid["base"] == "triangle"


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
    rendered = NativeSvgRenderer().render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports
