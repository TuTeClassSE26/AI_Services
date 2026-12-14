"""Plane construction template: grade 9-10 textbook figures built step by step."""

import math

import pytest
from app.schemas.stem_visual import VisualPolicy, VisualStatus
from app.services.assignment_generation.figure_first import (
    figure_data_fragments,
    figure_measurements,
    stem_leaks_figure_data,
)
from app.services.assignment_generation.figures.catalog import FIGURE_FAMILIES
from app.services.assignment_generation.visual_affinity import (
    VisualAffinity,
    classify_topic,
)
from app.services.stem_visual.native_svg_renderer import NativeSvgRenderer
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.templates.general_triangle import TemplateMatchStatus
from app.services.stem_visual.templates.plane_construction import (
    ConstructionError,
    construction_measurements,
    parse_plane_construction_evidence,
    run_construction,
)

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)

HARD_FIGURES = {
    "tangent_secant": (
        "Cho đường tròn (O; 5 cm) và điểm A nằm ngoài đường tròn sao cho OA = 13 cm. "
        "Kẻ các tiếp tuyến AB, AC với (O) (B, C là các tiếp điểm). Gọi H là giao điểm "
        "của OA và BC. Kẻ cát tuyến AMN với (O) (M nằm giữa A và N). Gọi I là trung "
        "điểm của MN."
    ),
    "orthocenter_in_circle": (
        "Cho tam giác ABC nhọn (AB < AC) nội tiếp đường tròn (O; R). Các đường cao "
        "AD, BE, CF của tam giác ABC cắt nhau tại H. Kẻ đường kính AK của (O). Gọi M "
        "là trung điểm của BC."
    ),
    "semicircle_tangent": (
        "Cho nửa đường tròn (O) đường kính AB = 10 cm. Lấy điểm C thuộc nửa đường tròn "
        "sao cho góc AOC = 60°. Kẻ CH vuông góc với AB tại H. Tiếp tuyến tại C của (O) "
        "cắt đường thẳng AB tại D."
    ),
    "right_triangle_projections": (
        "Cho tam giác ABC vuông tại A có AB = 6 cm, AC = 8 cm. Kẻ đường cao AH của tam "
        "giác ABC. Gọi D, E lần lượt là hình chiếu của H trên AB, AC."
    ),
    "chord_bcef": (
        "Cho đường tròn (O; R) và dây BC không đi qua tâm. Lấy điểm A thuộc cung lớn BC. "
        "Các đường cao BE, CF của tam giác ABC cắt nhau tại H. Chứng minh tứ giác BCEF "
        "nội tiếp."
    ),
    "cyclic_quadrilateral": (
        "Cho tứ giác ABCD nội tiếp đường tròn (O). Hai đường chéo AC và BD cắt nhau tại I."
    ),
    "square_intersection": (
        "Cho hình vuông ABCD cạnh 4 cm. Gọi M là trung điểm của BC. Đường thẳng AM cắt "
        "DC tại E."
    ),
    "tangent_line_through_center": (
        "Cho đường tròn (O; 3 cm), điểm A nằm ngoài đường tròn sao cho OA = 6 cm. Kẻ "
        "tiếp tuyến AB với (O) (B là tiếp điểm). Đường thẳng AO cắt (O) tại C và D "
        "(C nằm giữa A và O)."
    ),
}


def _dist(state, a: str, b: str) -> float:
    (x1, y1), (x2, y2) = state.points[a], state.points[b]
    return math.hypot(x1 - x2, y1 - y2)


@pytest.mark.parametrize("stem", HARD_FIGURES.values(), ids=HARD_FIGURES.keys())
def test_hard_figures_parse_as_constructions(stem: str) -> None:
    evidence = parse_plane_construction_evidence(stem)
    assert evidence.match_status == TemplateMatchStatus.SUPPORTED, evidence.reason
    assert evidence.template_id == "plane_construction_v1"
    assert len(evidence.statements) >= 2


@pytest.mark.parametrize("stem", HARD_FIGURES.values(), ids=HARD_FIGURES.keys())
async def test_hard_figures_pass_the_full_pipeline(stem: str) -> None:
    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (result.reason, result.findings)
    assert result.problem_data.domain == "math.plane_construction"
    rendered = NativeSvgRenderer().render(result.spec)
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot,
        result.problem_data,
        result.requirement,
        result.spec,
        rendered,
    )
    assert all(report.passed for report in reports), [
        (report.gate_id, report.findings) for report in reports if not report.passed
    ]


def test_tangent_geometry_is_exact() -> None:
    state, _ = run_construction(HARD_FIGURES["tangent_secant"])
    assert _dist(state, "O", "B") == pytest.approx(5)
    assert _dist(state, "A", "B") == pytest.approx(12)
    assert _dist(state, "A", "C") == pytest.approx(12)
    # OB ⊥ AB and H is the foot on OA: OH = OB² / OA.
    assert _dist(state, "O", "H") == pytest.approx(25 / 13)
    # M lies between A and N.
    assert _dist(state, "A", "M") < _dist(state, "A", "N")


def test_right_triangle_altitude_is_exact() -> None:
    state, _ = run_construction(HARD_FIGURES["right_triangle_projections"])
    assert _dist(state, "B", "C") == pytest.approx(10)
    assert _dist(state, "A", "H") == pytest.approx(4.8)
    assert _dist(state, "D", "E") == pytest.approx(4.8)


def test_measurements_cover_only_the_determined_part() -> None:
    text = construction_measurements(HARD_FIGURES["right_triangle_projections"])
    assert "BC = 10" in text
    assert "AH = 4.8" in text
    # A point placed freely on an arc has no exact measurements.
    free = construction_measurements(HARD_FIGURES["cyclic_quadrilateral"])
    assert "AC =" not in free


@pytest.mark.parametrize(
    "stem",
    [
        "Cho tam giác ABC vuông tại A. Tính độ dài cạnh BC.",
        "Trong mặt phẳng Oxy, cho đường tròn (C): x^2 + y^2 = 4.",
        "Cho hình chóp S.ABCD có đáy là hình vuông cạnh a.",
    ],
)
def test_non_construction_texts_are_not_supported(stem: str) -> None:
    evidence = parse_plane_construction_evidence(stem)
    assert evidence.match_status != TemplateMatchStatus.SUPPORTED


def test_unknown_sentence_is_rejected_not_dropped() -> None:
    with pytest.raises(ConstructionError):
        run_construction(
            "Cho đường tròn (O; 5 cm). Vẽ hình xoắn ốc Archimedes quanh O."
        )


def test_plane_topics_require_a_figure() -> None:
    for topic in (
        "Tiếp tuyến của đường tròn",
        "Góc nội tiếp",
        "Tứ giác nội tiếp",
        "Hệ thức lượng trong tam giác vuông",
    ):
        assert classify_topic(topic) == (VisualAffinity.REQUIRED, "plane_geometry")
    assert classify_topic("Phương trình đường tròn")[1] != "plane_geometry"
    assert "math.plane_construction" in FIGURE_FAMILIES["plane_geometry"].domains


def test_figure_data_does_not_leak_into_the_stem() -> None:
    source = HARD_FIGURES["semicircle_tangent"]
    assert figure_data_fragments(source)
    assert stem_leaks_figure_data(
        "Cho hình vẽ, biết AB = 10 cm. Tính CD.", source
    )
    assert not stem_leaks_figure_data(
        "Dựa vào hình vẽ, tính độ dài đoạn CD.", source
    )
    measurements = figure_measurements(source)
    assert "CD = 8.66" in measurements
    assert "OD = 10" in measurements
