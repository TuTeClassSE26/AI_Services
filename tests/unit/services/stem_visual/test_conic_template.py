"""Standard Cartesian conics are derived from the equation's parameters."""

import pytest
from app.schemas.stem_visual import PolylineElement, VisualPolicy, VisualStatus
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.templates.conic import parse_conic_evidence
from app.services.stem_visual.templates.right_triangle import TemplateMatchStatus
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stem,kind",
    [
        ("Vẽ elip có phương trình x^2/9 + y^2/4 = 1.", "ellipse"),
        ("Vẽ hypebol có phương trình x^2/9 - y^2/4 = 1.", "hyperbola"),
        ("Vẽ parabol có phương trình y^2 = 4x.", "sideways_parabola"),
        ("Vẽ parabol có phương trình x^2 = -2y.", "vertical_parabola"),
    ],
)
async def test_conic_rendered_from_explicit_equation(stem, kind):
    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.conic_data[0] == kind
    for axis in ("x", "y"):
        assert any(
            e.id == f"s_axis_{axis}_arrow" and e.arrow_end for e in result.spec.elements
        )
        assert any(
            e.id == f"lbl_axis_{axis}" and e.text == axis for e in result.spec.elements
        )
    assert any(
        isinstance(e, PolylineElement)
        and e.id.startswith("curve_conic")
        or isinstance(e, PolylineElement)
        and e.id.startswith("curve_branch")
        for e in result.spec.elements
    )
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports


@pytest.mark.parametrize("fraction_command", ["frac", "dfrac", "tfrac"])
def test_hyperbola_latex_fractions_match_standard_conic(fraction_command):
    stem = (
        "Trong mặt phẳng tọa độ Oxy, cho hypebol "
        rf"\{fraction_command}{{x^{{2}}}}{{16}} - \{fraction_command}{{y^2}}{{9}} = 1. "
        "Hãy tính tọa độ các tiêu điểm của hypebol."
    )
    evidence = parse_conic_evidence(stem)
    assert evidence.match_status == TemplateMatchStatus.SUPPORTED
    assert evidence.template_id == "conic_standard_v1"
    assert evidence.kind == "hyperbola"
    assert evidence.parameters == (16.0, 9.0)


@pytest.mark.asyncio
async def test_hyperbola_latex_fractions_generate_visual():
    stem = (
        r"Trong mặt phẳng tọa độ Oxy, cho hypebol \frac{x^2}{16} - \frac{y^2}{9} = 1. "
        "Hãy tính tọa độ các tiêu điểm của hypebol."
    )
    result = await StemVisualPipeline().run_pipeline(
        make_snapshot(stem), policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, result.reason
    assert result.problem_data.conic_data == ("hyperbola", 16.0, 9.0)


@pytest.mark.asyncio
async def test_parabola_focal_chord_rendered():
    stem = (
        "Trong mặt phẳng tọa độ Oxy, cho parabol (P) : y^2 = 12x. "
        "Một đường thẳng d đi qua tiêu điểm của (P) và cắt (P) tại hai điểm phân biệt A, B. "
        "Biết rằng trung điểm của đoạn AB có tung độ bằng -2. "
        "Hãy lập phương trình đường thẳng d và tính độ dài đoạn AB."
    )
    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED, (
        result.reason,
        result.findings,
    )
    assert result.problem_data.domain == "math.conic"
    chord = result.problem_data.conic_chord
    assert chord is not None
    assert chord.focus == (3.0, 0.0)
    assert chord.focus_label == "F"
    assert chord.point_a_label == "A"
    assert chord.point_b_label == "B"
    assert chord.midpoint_label == "M"
    assert chord.projection_val == -2.0
    assert chord.projection_label == "-2"

    elem_ids = {e.id for e in result.spec.elements}
    assert {
        "p_O",
        "p_F",
        "p_A",
        "p_B",
        "p_M",
        "s_AB",
        "proj_M",
        "curve_conic",
        "lbl_line_d",
        "lbl_val_y",
    }.issubset(elem_ids)

    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, result.problem_data, result.requirement, result.spec, rendered
    )
    assert all(report.passed for report in reports), reports
