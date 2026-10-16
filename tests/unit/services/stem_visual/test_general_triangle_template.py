"""Unit tests for General Triangle (SAS) Template."""

import pytest
from app.schemas.assignment_generation import QuestionKind, VerificationStatus
from app.schemas.stem_visual import (
    FinalQuestionSnapshot,
    LabelElement,
    PolylineElement,
    SnapshotMcqChoice,
    SnapshotTrueFalseStatement,
    VisualPolicy,
    VisualStatus,
)
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.snapshot_adapter import compute_canonical_snapshot_hash
from app.services.stem_visual.templates.general_triangle import (
    TemplateMatchStatus,
    parse_general_triangle_evidence,
)


def make_snapshot(stem: str) -> FinalQuestionSnapshot:
    """Helper to create a standard test snapshot."""
    draft = FinalQuestionSnapshot(
        job_id="job_test_gen_tri",
        sequence=1,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem=stem,
        choices=(
            SnapshotMcqChoice(label="A", content="13.9 cm"),
            SnapshotMcqChoice(label="B", content="14 cm"),
        ),
        correct_labels=("A",),
        final_answer="13.9 cm",
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="temp",
    )
    correct_hash = compute_canonical_snapshot_hash(draft)
    return FinalQuestionSnapshot(
        job_id="job_test_gen_tri",
        sequence=1,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem=stem,
        choices=(
            SnapshotMcqChoice(label="A", content="13.9 cm"),
            SnapshotMcqChoice(label="B", content="14 cm"),
        ),
        correct_labels=("A",),
        final_answer="13.9 cm",
        verification_status=VerificationStatus.PASSED,
        snapshot_hash=correct_hash,
    )


def test_parse_general_triangle_evidence_120_degree():
    stem = (
        "Cho tam giác $ABC$ có $\\widehat{A}=120^\\circ$, $AB=7$ cm, $AC=9$ cm. "
        "a) Tính độ dài cạnh $BC$. b) Từ kết quả đó, hãy tính $\\sin B$, $\\cos B$ và $\\tan B$."
    )
    evidence = parse_general_triangle_evidence(stem)
    assert evidence.match_status == TemplateMatchStatus.SUPPORTED
    assert evidence.triangle_name == "ABC"
    assert evidence.angle_vertex == "A"
    assert evidence.angle_degrees == 120.0
    assert len(evidence.given_sides) == 2
    assert ("AB", 7.0, "cm") in evidence.given_sides
    assert ("AC", 9.0, "cm") in evidence.given_sides
    assert evidence.unknown_target == "BC"


@pytest.mark.asyncio
async def test_general_triangle_pipeline_execution():
    pipeline = StemVisualPipeline()
    stem = (
        "Cho tam giác $ABC$ có $\\widehat{A}=120^\\circ$, $AB=7$ cm, $AC=9$ cm. "
        "a) Tính độ dài cạnh $BC$."
    )
    snapshot = make_snapshot(stem)
    result = await pipeline.run_pipeline(snapshot, policy=VisualPolicy.REQUIRED)

    assert result.is_successful is True
    assert result.status == VisualStatus.SPEC_GENERATED
    spec = result.spec
    assert spec is not None
    assert any(
        isinstance(element, LabelElement) and element.text == "120°"
        for element in spec.elements
    )
    assert any(
        isinstance(element, PolylineElement) and element.id == "arc_ANG_A"
        for element in spec.elements
    )

    from app.services.stem_visual.renderer import TrustedSvgRenderer

    render_res = TrustedSvgRenderer().render(spec)
    assert render_res.is_successful is True
    svg_str = render_res.output_bytes.decode("utf-8")
    assert "<svg" in svg_str
    assert "A" in svg_str
    assert "B" in svg_str
    assert "C" in svg_str
    assert "7 cm" in svg_str
    assert "9 cm" in svg_str
    assert "120°" in svg_str
    assert "?" in svg_str

    # Test TikzSvgRenderer fallback and StrictTriangleSvgVerifier (G6-G9)
    from app.services.stem_visual.strict_svg_verifier import StrictTriangleSvgVerifier
    from app.services.stem_visual.tikz_renderer import TikzSvgRenderer

    renderer = TikzSvgRenderer("sha256:" + "0" * 64)
    tikz_res = renderer.render(spec)
    assert tikz_res.is_successful is True
    assert tikz_res.source_tex is not None
    assert "\\begin{tikzpicture}" in tikz_res.source_tex

    # G7-G9 verification
    verifier = StrictTriangleSvgVerifier()
    reports = verifier.verify_output(
        snapshot, result.problem_data, result.requirement, spec, tikz_res
    )
    for report in reports:
        assert (
            report.passed is True
        ), f"Gate {report.gate_name} failed: {report.findings}"


@pytest.mark.asyncio
async def test_general_triangle_area_question_reaches_spec_generation():
    stem = (
        "Cho tam giác $ABC$ có $AB=6$, $AC=8$ và $\\widehat{A}=30^\\circ$. "
        "Hãy tính diện tích tam giác $ABC$."
    )
    evidence = parse_general_triangle_evidence(stem)
    assert evidence.match_status == TemplateMatchStatus.SUPPORTED
    assert evidence.unknown_target == "ABC"

    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.status == VisualStatus.SPEC_GENERATED
    assert result.problem_data is not None
    assert result.problem_data.unknowns[0].target == "ABC"
    assert result.problem_data.unknowns[0].quantity == "area"


@pytest.mark.asyncio
async def test_general_triangle_without_units_keeps_plain_numeric_labels():
    stem = (
        "Cho tam giác ABC có AB = 6, AC = 8 và góc A = 30°. "
        "Tính diện tích tam giác ABC."
    )
    evidence = parse_general_triangle_evidence(stem)
    assert evidence.match_status == TemplateMatchStatus.SUPPORTED
    assert ("AB", 6.0, "") in evidence.given_sides
    assert ("AC", 8.0, "") in evidence.given_sides

    snapshot = make_snapshot(stem)
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.is_successful, result.error_message
    assert result.spec is not None
    labels = {
        element.label for element in result.spec.elements if hasattr(element, "label")
    }
    assert "6" in labels and "8" in labels
    assert "6 cm" not in labels and "8 cm" not in labels

    from app.services.stem_visual.renderer import TrustedSvgRenderer

    svg = TrustedSvgRenderer().render(result.spec).output_bytes.decode("utf-8")
    assert ">6</text>" in svg and ">8</text>" in svg
    assert "6 cm" not in svg and "8 cm" not in svg

    from xml.etree import ElementTree as ET

    root = ET.fromstring(svg)
    nodes = {node.get("id"): node for node in root.iter() if node.get("id")}
    ac = nodes["s_AC"]
    ac_label = nodes["lbl_s_AC"]
    midpoint_y = (float(ac.get("y1")) + float(ac.get("y2"))) / 2
    assert ac_label.text == "8"
    assert float(ac_label.get("y")) < midpoint_y


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", [QuestionKind.TRUE_FALSE, QuestionKind.ESSAY])
@pytest.mark.parametrize(
    "stem",
    [
        "Cho tam giác ABC có AB = 6, AC = 8 và góc A = 30°. Dựa vào hình, xét các dữ kiện đã cho.",
        "Xét tam giác $ABC$ có $AB = 7$, $AC = 5$ và $\\widehat{A} = 120^\\circ$. "
        "Hãy xác định tính đúng sai của các mệnh đề sau.",
    ],
)
async def test_general_triangle_without_requested_unknown_renders_given_diagram(
    kind, stem
):
    fields = (
        {
            "statements": (
                SnapshotTrueFalseStatement(
                    id="a", content="Tam giác ABC có góc A bằng 30°.", is_correct=True
                ),
            ),
        }
        if kind == QuestionKind.TRUE_FALSE
        else {"final_answer": "12"}
    )
    draft = FinalQuestionSnapshot(
        job_id="job_gen_tri_no_unknown",
        sequence=1,
        question_version=1,
        question_type=kind,
        stem=stem,
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="temp",
        **fields,
    )
    snapshot = draft.model_copy(
        update={"snapshot_hash": compute_canonical_snapshot_hash(draft)}
    )
    result = await StemVisualPipeline().run_pipeline(
        snapshot, policy=VisualPolicy.REQUIRED
    )
    assert result.is_successful, (result.detail_code, result.findings)
    assert result.problem_data is not None and result.problem_data.unknowns == ()
    assert result.spec is not None
    assert all(
        getattr(element, "label", None) != "?" for element in result.spec.elements
    )
    if kind == QuestionKind.TRUE_FALSE and "120" in stem:
        from app.services.stem_visual.strict_svg_verifier import (
            StrictTriangleSvgVerifier,
        )
        from app.services.stem_visual.tikz_renderer import TikzSvgRenderer

        output = TikzSvgRenderer("sha256:" + "0" * 64).render(result.spec)
        assert output.is_successful
        reports = StrictTriangleSvgVerifier().verify_output(
            snapshot, result.problem_data, result.requirement, result.spec, output
        )
        assert all(report.passed for report in reports), reports
