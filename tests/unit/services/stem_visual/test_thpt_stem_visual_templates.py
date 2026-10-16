"""Unit tests for expanded THPT STEM Visual templates: Solid Geometry, Function Graphs, Variation Tables."""

import pytest
from app.schemas.assignment_generation import QuestionKind, VerificationStatus
from app.schemas.stem_visual import (
    FinalQuestionSnapshot,
    Necessity,
    PointElement,
    SegmentElement,
    SnapshotMcqChoice,
    VisualPolicy,
    VisualRequirement,
    VisualStatus,
    VisualType,
)
from app.services.stem_visual.need_assessor import DefaultNeedAssessor
from app.services.stem_visual.problem_extractor import RuleBasedProblemExtractor
from app.services.stem_visual.problem_validator import DefaultProblemValidator
from app.services.stem_visual.renderer import TrustedSvgRenderer
from app.services.stem_visual.snapshot_adapter import compute_canonical_snapshot_hash
from app.services.stem_visual.spec_generator import RuleBasedSpecGenerator
from app.services.stem_visual.spec_validator import DefaultSpecValidator


def make_snapshot(stem: str) -> FinalQuestionSnapshot:
    draft = FinalQuestionSnapshot(
        job_id="job_thpt_test",
        sequence=1,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem=stem,
        choices=(
            SnapshotMcqChoice(label="A", content="4 cm"),
            SnapshotMcqChoice(label="B", content="5 cm"),
        ),
        correct_labels=("A",),
        final_answer="4 cm",
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="temp",
    )
    correct_hash = compute_canonical_snapshot_hash(draft)
    return draft.model_copy(update={"snapshot_hash": correct_hash})


@pytest.mark.asyncio
async def test_solid_geometry_pyramid_quad_pipeline():
    """Verify solid geometry S.ABCD template through extraction, spec, validation, and rendering."""
    stem = "Cho hình chóp S.ABCD có đáy ABCD là hình vuông cạnh AB = 4 cm, SA vuông góc với đáy và SA = 3 cm. Tính SC."
    snap = make_snapshot(stem)

    # 1. Need Assessor
    assessor = DefaultNeedAssessor()
    need = assessor.assess_need(snap, policy=VisualPolicy.REQUIRED)
    assert need.status == VisualStatus.PENDING
    assert need.is_required is True

    # 2. Problem Extractor
    extractor = RuleBasedProblemExtractor()
    extracted = await extractor.extract_problem_data(snap)
    assert extracted.is_successful is True
    prob = extracted.candidate_data
    assert prob is not None
    assert prob.domain == "math.solid_geometry"
    assert len(prob.objects) == 13  # 5 points + 8 segments

    # 3. Problem Validator
    p_validator = DefaultProblemValidator()
    p_valid = p_validator.validate_problem(snap, prob)
    assert p_valid.is_valid is True

    # 4. Spec Generator
    spec_gen = RuleBasedSpecGenerator()
    req = VisualRequirement(
        visual_type=VisualType.SOLID_GEOMETRY, necessity=Necessity.REQUIRED
    )
    spec_res = await spec_gen.generate_spec(prob, req)
    assert spec_res.is_successful is True
    spec = spec_res.spec
    assert spec is not None
    assert len(spec.elements) == 13  # 5 points + 8 segments

    # Check dashed vs solid
    dashed_segs = [
        e
        for e in spec.elements
        if isinstance(e, SegmentElement) and e.style == "dashed"
    ]
    solid_segs = [
        e for e in spec.elements if isinstance(e, SegmentElement) and e.style == "solid"
    ]
    assert len(dashed_segs) >= 2  # Hidden edges are dashed
    assert len(solid_segs) >= 4  # Visible edges are solid

    # 5. Spec Validator
    s_validator = DefaultSpecValidator()
    s_valid = s_validator.validate_spec(spec, prob, req)
    assert s_valid.is_valid is True

    # 6. Trusted Svg Renderer
    renderer = TrustedSvgRenderer()
    render_res = renderer.render(spec)
    assert render_res.is_successful is True
    svg_text = render_res.output_bytes.decode("utf-8")
    assert 'stroke-dasharray="6,4"' in svg_text
    assert "<circle" in svg_text
    assert "<line" in svg_text


@pytest.mark.asyncio
async def test_solid_geometry_pyramid_tri_pipeline():
    """Verify solid geometry S.ABC template through extraction and rendering."""
    stem = "Cho hình chóp S.ABC có đáy là tam giác với AB = 3 cm, BC = 4 cm. Tính SA."
    snap = make_snapshot(stem)

    assessor = DefaultNeedAssessor()
    need = assessor.assess_need(snap, policy=VisualPolicy.REQUIRED)
    assert need.status == VisualStatus.PENDING

    extractor = RuleBasedProblemExtractor()
    extracted = await extractor.extract_problem_data(snap)
    assert extracted.is_successful is True
    prob = extracted.candidate_data
    assert prob.domain == "math.solid_geometry"
    assert len(prob.objects) == 10  # 4 points + 6 segments

    spec_gen = RuleBasedSpecGenerator()
    req = VisualRequirement(
        visual_type=VisualType.SOLID_GEOMETRY, necessity=Necessity.REQUIRED
    )
    spec_res = await spec_gen.generate_spec(prob, req)
    assert spec_res.is_successful is True

    # In S.ABC, AC is dashed (the back edge)
    ac_seg = next(
        e
        for e in spec_res.spec.elements
        if isinstance(e, SegmentElement) and "AC" in e.id or "CA" in e.id
    )
    assert ac_seg.style == "dashed"


@pytest.mark.asyncio
async def test_function_graph_parabola_pipeline():
    """Verify function graph parabola template through extraction, spec, validation, and rendering."""
    stem = "Cho parabol (P): y = x^2 - 4x + 3. Tìm tọa độ đỉnh I của parabol."
    snap = make_snapshot(stem)

    # 1. Need Assessor
    assessor = DefaultNeedAssessor()
    need = assessor.assess_need(snap, policy=VisualPolicy.REQUIRED)
    assert need.status == VisualStatus.PENDING

    # 2. Problem Extractor
    extractor = RuleBasedProblemExtractor()
    extracted = await extractor.extract_problem_data(snap)
    assert extracted.is_successful is True
    prob = extracted.candidate_data
    assert prob.domain == "math.function_graph"

    # 3. Problem Validator
    p_validator = DefaultProblemValidator()
    p_valid = p_validator.validate_problem(snap, prob)
    assert p_valid.is_valid is True

    # 4. Spec Generator
    spec_gen = RuleBasedSpecGenerator()
    req = VisualRequirement(
        visual_type=VisualType.FUNCTION_GRAPH, necessity=Necessity.REQUIRED
    )
    spec_res = await spec_gen.generate_spec(prob, req)
    assert spec_res.is_successful is True
    spec = spec_res.spec

    # Check origin O, vertex I, axes segments
    point_labels = {
        e.label for e in spec.elements if isinstance(e, PointElement) and e.label
    }
    assert "O" in point_labels
    assert "I" in point_labels
    assert "x" in point_labels
    assert "y" in point_labels

    # 5. Spec Validator
    s_validator = DefaultSpecValidator()
    s_valid = s_validator.validate_spec(spec, prob, req)
    assert s_valid.is_valid is True

    # 6. Renderer
    renderer = TrustedSvgRenderer()
    render_res = renderer.render(spec)
    assert render_res.is_successful is True
    assert render_res.mime_type == "image/svg+xml"


@pytest.mark.asyncio
async def test_variation_table_pipeline():
    """Verify variation table template through extraction, spec, validation, and rendering."""
    stem = "Cho hàm số y = x^2 - 2x + 1 có bảng biến thiên. Xác định khoảng đồng biến."
    snap = make_snapshot(stem)

    # 1. Need Assessor
    assessor = DefaultNeedAssessor()
    need = assessor.assess_need(snap, policy=VisualPolicy.REQUIRED)
    assert need.status == VisualStatus.PENDING

    # 2. Problem Extractor
    extractor = RuleBasedProblemExtractor()
    extracted = await extractor.extract_problem_data(snap)
    assert extracted.is_successful is True
    prob = extracted.candidate_data
    assert prob.domain == "math.variation_table"

    # 3. Spec Generator
    spec_gen = RuleBasedSpecGenerator()
    req = VisualRequirement(
        visual_type=VisualType.VARIATION_TABLE, necessity=Necessity.REQUIRED
    )
    spec_res = await spec_gen.generate_spec(prob, req)
    assert spec_res.is_successful is True
    spec = spec_res.spec

    # Row headers x, y', y
    labels = {e.label for e in spec.elements if isinstance(e, PointElement) and e.label}
    assert "x" in labels
    assert "y'" in labels
    assert "y" in labels
    assert all(not e.visible for e in spec.elements if isinstance(e, PointElement))
    variation_arrows = [
        e
        for e in spec.elements
        if isinstance(e, SegmentElement) and e.id.startswith("s_arr_")
    ]
    assert len(variation_arrows) == 2 and all(e.arrow_end for e in variation_arrows)

    # 4. Spec Validator
    s_validator = DefaultSpecValidator()
    s_valid = s_validator.validate_spec(spec, prob, req)
    assert s_valid.is_valid is True

    # 5. Renderer
    renderer = TrustedSvgRenderer()
    render_res = renderer.render(spec)
    assert render_res.is_successful is True
    assert b"<circle" not in render_res.output_bytes
