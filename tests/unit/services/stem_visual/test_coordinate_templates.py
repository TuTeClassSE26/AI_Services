"""Coordinate diagrams must bind plotted locations to the source question.

The wording is read into a figure description (figure_ir) and drawn by its renderer.
"""

import json
from dataclasses import replace

import pytest
from app.schemas.stem_visual import (
    PointElement,
    PolylineElement,
    SegmentElement,
    VisualPolicy,
    VisualStatus,
)
from app.services.stem_visual.native_svg_renderer import NativeSvgRenderer
from app.services.stem_visual.need_assessor import DefaultNeedAssessor
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.snapshot_adapter import compute_canonical_snapshot_hash
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.templates.coordinate import parse_coordinate_evidence
from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)


async def _run(snapshot):
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.domain == "math.figure_ir"
    rendered = NativeSvgRenderer().render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports
    ir = json.loads(result.problem_data.figure_ir)
    return result, ir[ir["kind"]], rendered


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("stem", "names", "vectors"),
    [
        ("Trong mặt phẳng Oxy, cho A(1;2), B(4;-1). Vẽ các điểm A, B.", ("A", "B"), []),
        ("Trong hệ tọa độ Oxy, cho A(1;2), B(4;-1). Vẽ vectơ AB.", ("A", "B"), ["AB"]),
        ("Trong không gian Oxyz, cho A(1;2;3), B(4;-1;2). Vẽ A và B.", ("A", "B"), []),
        (
            "Trên mặt phẳng tọa độ Oxy, máy bay đi từ M(-6;4) đến N(2;-2). Hãy vẽ quỹ đạo của máy bay.",
            ("M", "N"),
            ["MN"],
        ),
    ],
)
async def test_coordinate_diagram_passes_full_local_gates(stem, names, vectors):
    result, figure, _ = await _run(make_snapshot(stem))
    points = {e.id: e for e in result.spec.elements if isinstance(e, PointElement)}
    first, second = names
    assert {f"p_{first}", f"p_{second}"} <= set(points)
    assert figure["vectors"] == vectors


@pytest.mark.parametrize(
    "stem",
    [
        "Trên Oxy, cho A(1;2). Vẽ đồ thị hàm số y=x^3-1.",
        "Trong Oxyz, cho A(1;2;3). Vẽ mặt cầu tâm A.",
        "Cho sáu điểm A, B, C, D, E, F trên một lưới ô vuông. Xác định các cặp vectơ bằng nhau.",
    ],
)
def test_point_parser_does_not_claim_other_diagrams_or_invent_points(stem):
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
    snapshot = make_snapshot(stem)
    result, figure, rendered = await _run(snapshot)
    assert figure["vectors"] == ["AB", "AC"]
    arrows = [
        e
        for e in result.spec.elements
        if isinstance(e, SegmentElement)
        and e.arrow_end
        and not e.from_point.startswith("p_axis")
    ]
    assert {(e.from_point, e.to_point) for e in arrows} == {
        ("p_A", "p_B"),
        ("p_A", "p_C"),
    }
    guides = {e.id: e for e in result.spec.elements if isinstance(e, PolylineElement)}
    for point in ("A", "B", "C"):
        assert guides[f"curve_guide_{point}_x"].style == "dashed"
        assert guides[f"curve_guide_{point}_y"].style == "dashed"
    ids = [e.id for e in result.spec.elements]
    assert len(ids) == len(set(ids))
    without_arrow = replace(
        rendered,
        output_bytes=rendered.output_bytes.replace(
            b' marker-end="url(#vector-arrow)"', b""
        ),
    )
    assert without_arrow.output_bytes != rendered.output_bytes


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
    _, figure, _ = await _run(snapshot)
    assert figure["vectors"] == ["AB"]
    assert [p["name"] for p in figure["points"]] == ["A", "B", "C"]


@pytest.mark.asyncio
async def test_a_triangle_without_coordinates_is_sketched_with_its_named_points():
    snapshot = make_snapshot(
        r"Trong tam giác ABC, M, N là trung điểm AB, AC; G là trọng tâm. "
        r"Dựng các vectơ $\overrightarrow{AG}$, $\overrightarrow{AM}$, $\overrightarrow{AN}$."
    )
    _, figure, _ = await _run(snapshot)
    points = {p["name"]: (p["x"], p["y"]) for p in figure["points"]}
    a, b, c = points["A"], points["B"], points["C"]
    assert points["M"] == ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    assert points["N"] == ((a[0] + c[0]) / 2, (a[1] + c[1]) / 2)
    assert figure["axes"] is False and figure["polygons"] == ["ABC"]
    assert figure["vectors"] == ["AG", "AM", "AN"]


_VECTOR_CHAPTER_BASE = (
    "Trong mặt phẳng Oxy, cho các điểm A(1; 2), B(4; 6), C(5; 1). Vẽ tam giác ABC. "
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("construction", "expected", "vectors"),
    [
        (
            "Vẽ đường thẳng BC. Lấy H là chân đường cao kẻ từ A xuống BC. Lấy M là trung điểm của BC. "
            "Lấy D là điểm đối xứng của A qua M. Vẽ các đoạn thẳng AH, BC, AD, HD. Vẽ các vectơ BC và HD.",
            {"H": (121 / 26, 71 / 26), "M": (4.5, 3.5), "D": (8.0, 5.0)},
            {"BC", "HD"},
        ),
        (
            "Lấy G là trọng tâm tam giác ABC. Lấy D sao cho vectơ AD = vectơ AB + vectơ AC. "
            "Vẽ các đoạn thẳng BG, CG, HD. Vẽ các vectơ AB, AC, AD.",
            {"G": (10 / 3, 3.0), "D": (8.0, 5.0)},
            {"AB", "AC", "AD"},
        ),
        (
            "Lấy M là trung điểm của BC. Lấy D là điểm đối xứng của A qua M. "
            "Dựng vectơ AN = 2 vectơ BC để xác định điểm N. Lấy K là trung điểm của DN. "
            "Vẽ các đoạn thẳng AN, DN, MK, AK. Vẽ các vectơ BC, AN, AM, AK.",
            {"D": (8.0, 5.0), "N": (3.0, -8.0), "K": (5.5, -1.5)},
            {"BC", "AN", "AM", "AK"},
        ),
        (
            r"Gọi H là hình chiếu của A trên BC và D là điểm sao cho "
            r"$\overrightarrow{HD}=\frac{1}{2}\overrightarrow{BC}$.",
            {"H": (121 / 26, 71 / 26), "D": (121 / 26 + 0.5, 71 / 26 - 2.5)},
            {"HD", "BC"},
        ),
    ],
)
async def test_vector_chapter_constructed_points_are_computed(
    construction, expected, vectors
):
    """Points built from the given ones (feet, midpoints, reflections, vector relations)
    are computed, so the figure draws every named point and no LLM guess is needed."""
    draft = make_snapshot(
        "Quan sát hình vẽ bên, hãy chọn mệnh đề đúng về các vectơ trên hình."
    )
    snapshot = draft.model_copy(
        update={
            "figure_source": _VECTOR_CHAPTER_BASE + construction,
            "visual_role": "data",
        }
    )
    snapshot = snapshot.model_copy(
        update={"snapshot_hash": compute_canonical_snapshot_hash(snapshot)}
    )
    _, figure, _ = await _run(snapshot)
    points = {p["name"]: (p["x"], p["y"]) for p in figure["points"]}
    for name, (x, y) in expected.items():
        assert points[name] == pytest.approx((x, y), abs=1e-6), name
    assert vectors <= set(figure["vectors"])
    assert "ABC" in figure["polygons"]


def test_llm_description_with_placeholder_points_is_rejected():
    """A model that cannot compute H, M, D puts them all at (0; 0); the guard refuses it."""
    from app.services.figure_ir.models import FigureIR
    from app.services.stem_visual.figure_ir_extractor import accept_description

    source = (
        _VECTOR_CHAPTER_BASE
        + "Lấy H là chân đường cao kẻ từ A xuống BC. Lấy M là trung điểm của BC."
    )
    body = {
        "axes": False,
        "points": [
            {"name": "A", "x": 1, "y": 2},
            {"name": "B", "x": 4, "y": 6},
            {"name": "C", "x": 5, "y": 1},
            {"name": "H", "x": 0, "y": 0},
            {"name": "M", "x": 0, "y": 0},
        ],
        "segments": ["AH", "BC"],
    }
    assert FigureIR.model_validate({"kind": "oxy", "oxy": body}) is not None
    assert accept_description(source, "oxy", body) is None
