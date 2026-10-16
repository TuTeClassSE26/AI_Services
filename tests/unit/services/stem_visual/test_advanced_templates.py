import pytest
from app.schemas.stem_visual import (
    Necessity,
    VisualPolicy,
    VisualRequirement,
    VisualStatus,
    VisualType,
)
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.problem_extractor import RuleBasedProblemExtractor
from app.services.stem_visual.problem_validator import DefaultProblemValidator
from app.services.stem_visual.spec_generator import RuleBasedSpecGenerator
from app.services.stem_visual.spec_validator import DefaultSpecValidator
from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
from app.services.stem_visual.templates.advanced import (
    parse_piecewise,
    parse_rational_sign,
)
from app.services.stem_visual.templates.arbitrary_section import (
    parse_arbitrary_section,
    section_polygon,
)
from app.services.stem_visual.tikz_renderer import TikzSvgRenderer

from tests.unit.services.stem_visual.test_thpt_stem_visual_templates import (
    make_snapshot,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stem,domain,template",
    [
        ("Xét dấu f(x)=(2x-1)/(x+3).", "math.rational_sign", "rational_sign_table_v1"),
        (
            "Vẽ đồ thị f(x)={x^2 khi x<0; 2x+1 khi x>=0}.",
            "math.piecewise_graph",
            "piecewise_graph_v1",
        ),
        (
            "Vẽ elip x^2/9+y^2/4=1 tịnh tiến theo vectơ (2;-1), quay góc 30°.",
            "math.transformed_conic",
            "transformed_conic_v1",
        ),
        (
            "Cho tứ diện S.ABC, M,N,P lần lượt là trung điểm của AB, AC, SB. Vẽ thiết diện qua M,N,P.",
            "math.arbitrary_section",
            "tetrahedron_arbitrary_section_v1",
        ),
    ],
)
async def test_advanced_template_pipeline(stem, domain, template):
    snapshot = make_snapshot(stem)
    extracted = await RuleBasedProblemExtractor().extract_problem_data(snapshot)
    assert extracted.is_successful, extracted.error_message
    data = extracted.candidate_data
    assert data.domain == domain
    assert data.visual_template == template
    assert DefaultProblemValidator().validate_problem(snapshot, data).is_valid
    requirement = VisualRequirement(
        visual_type=VisualType.FUNCTION_GRAPH, necessity=Necessity.REQUIRED
    )
    result = await RuleBasedSpecGenerator().generate_spec(data, requirement)
    assert result.is_successful, result.error_message
    validation = DefaultSpecValidator().validate_spec(result.spec, data, requirement)
    assert validation.is_valid, validation.findings
    pipeline = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert pipeline.status == VisualStatus.SPEC_GENERATED, (
        pipeline.reason,
        pipeline.findings,
    )
    rendered = TikzSvgRenderer("sha256:" + "0" * 64).render(pipeline.spec)
    assert rendered.is_successful, rendered.detail_code
    reports = StrictTriangleSvgVerifier().verify_output(
        snapshot, pipeline.problem_data, pipeline.requirement, pipeline.spec, rendered
    )
    assert all(report.passed for report in reports), reports


def test_rational_sign_has_pole_and_zero():
    assert parse_rational_sign("Xét dấu (2x-1)/(x+3)").coefficients == (2, -1, 1, 3)


def test_piecewise_rejects_domain_gap():
    assert (
        parse_piecewise("f(x)=x^2 khi x<0; x+1 khi x>0").match_status.value
        == "UNSUPPORTED"
    )


def test_arbitrary_section_has_four_vertices():
    evidence = parse_arbitrary_section(
        "Tứ diện S.ABC, M,N,P lần lượt là trung điểm của AB, AC, SB. Thiết diện qua M,N,P."
    )
    assert evidence.match_status.value == "SUPPORTED"
    _, polygon = section_polygon(evidence.data)
    assert len(polygon) == 5
