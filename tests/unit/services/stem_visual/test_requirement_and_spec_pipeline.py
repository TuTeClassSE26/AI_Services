"""Unit tests for Requirement Builder, Spec Generator/Validator, and StemVisualPipeline."""

import pytest
from app.schemas.assignment_generation import QuestionKind, VerificationStatus
from app.schemas.stem_visual import (
    FinalQuestionSnapshot,
    LengthConstraint,
    Necessity,
    PointElement,
    PointObject,
    ProblemData,
    ProblemUnknown,
    RightAngleConstraint,
    RightAngleMarkerElement,
    SegmentElement,
    SegmentObject,
    SnapshotMcqChoice,
    TriangleObject,
    VisualPolicy,
    VisualSpec,
    VisualStatus,
)
from app.services.stem_visual.pipeline import StemVisualPipeline
from app.services.stem_visual.requirement_builder import DefaultRequirementBuilder
from app.services.stem_visual.snapshot_adapter import compute_canonical_snapshot_hash
from app.services.stem_visual.spec_validator import DefaultSpecValidator


def make_valid_snapshot(
    stem: str = "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính độ dài cạnh BC.",
    final_answer: str = "5 cm",
) -> FinalQuestionSnapshot:
    draft = FinalQuestionSnapshot(
        job_id="job_pipe_100",
        sequence=1,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem=stem,
        choices=(
            SnapshotMcqChoice(label="A", content="5 cm"),
            SnapshotMcqChoice(label="B", content="6 cm"),
        ),
        correct_labels=("A",),
        final_answer=final_answer,
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="temp",
    )
    correct_hash = compute_canonical_snapshot_hash(draft)
    return FinalQuestionSnapshot(
        job_id="job_pipe_100",
        sequence=1,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem=stem,
        choices=(
            SnapshotMcqChoice(label="A", content="5 cm"),
            SnapshotMcqChoice(label="B", content="6 cm"),
        ),
        correct_labels=("A",),
        final_answer=final_answer,
        verification_status=VerificationStatus.PASSED,
        snapshot_hash=correct_hash,
    )


def make_sample_problem_data() -> ProblemData:
    return ProblemData(
        schema_version="1.0",
        problem_version=1,
        domain="math.geometry2d",
        objects=(
            PointObject(id="A"),
            PointObject(id="B"),
            PointObject(id="C"),
            SegmentObject(id="AB", endpoints=("A", "B")),
            SegmentObject(id="AC", endpoints=("A", "C")),
            SegmentObject(id="BC", endpoints=("B", "C")),
            TriangleObject(id="ABC", vertices=("A", "B", "C")),
        ),
        constraints=(
            RightAngleConstraint(id="RA_A", vertex="A", arms=("AB", "AC")),
            LengthConstraint(id="LEN_AB", target="AB", value=3.0, unit="cm"),
            LengthConstraint(id="LEN_AC", target="AC", value=4.0, unit="cm"),
        ),
        unknowns=(ProblemUnknown(target="BC", quantity="length"),),
    )


def test_spec_validator_detects_label_substring_mismatch():
    validator = DefaultSpecValidator()
    data = make_sample_problem_data()
    req = (
        DefaultRequirementBuilder()
        .build_requirement(data, policy=VisualPolicy.AUTO)
        .requirement
    )

    # Segment AB has constraint value 3 cm, but label text is "13 cm" (contains '3', but value is 13 != 3)
    invalid_spec = VisualSpec(
        elements=(
            PointElement(id="p_A", x=100.0, y=450.0, label="A"),
            PointElement(id="p_B", x=100.0, y=150.0, label="B"),
            PointElement(id="p_C", x=500.0, y=450.0, label="C"),
            SegmentElement(
                id="s_AB",
                from_point="p_A",
                to_point="p_B",
                label="13 cm",
                bindings=("AB", "LEN_AB"),
            ),
            SegmentElement(
                id="s_AC",
                from_point="p_A",
                to_point="p_C",
                label="4 cm",
                bindings=("AC", "LEN_AC"),
            ),
            SegmentElement(
                id="s_BC", from_point="p_B", to_point="p_C", label="?", bindings=("BC",)
            ),
            RightAngleMarkerElement(
                id="ram_RA_A",
                vertex="p_A",
                arm1="s_AB",
                arm2="s_AC",
                bindings=("RA_A",),
            ),
        )
    )

    res = validator.validate_spec(invalid_spec, data, req)
    assert res.is_valid is False
    assert any("does not match validated constraint value" in f for f in res.findings)


def test_spec_validator_detects_duplicate_element_ids():
    validator = DefaultSpecValidator()
    data = make_sample_problem_data()
    req = (
        DefaultRequirementBuilder()
        .build_requirement(data, policy=VisualPolicy.AUTO)
        .requirement
    )

    invalid_spec = VisualSpec(
        elements=(
            PointElement(id="p_A", x=100.0, y=450.0, label="A"),
            PointElement(id="p_A", x=200.0, y=250.0, label="A_dup"),
        )
    )

    res = validator.validate_spec(invalid_spec, data, req)
    assert res.is_valid is False
    assert any("Duplicate element ID in VisualSpec" in f for f in res.findings)


def test_spec_validator_detects_marker_arm_connection_mismatch():
    validator = DefaultSpecValidator()
    data = make_sample_problem_data()
    req = (
        DefaultRequirementBuilder()
        .build_requirement(data, policy=VisualPolicy.AUTO)
        .requirement
    )

    # Right angle marker at vertex A (p_A), but arm1 is segment s_BC (between B and C), which does not connect to A!
    invalid_spec = VisualSpec(
        elements=(
            PointElement(id="p_A", x=100.0, y=450.0, label="A"),
            PointElement(id="p_B", x=100.0, y=150.0, label="B"),
            PointElement(id="p_C", x=500.0, y=450.0, label="C"),
            SegmentElement(
                id="s_AB",
                from_point="p_A",
                to_point="p_B",
                label="3 cm",
                bindings=("AB", "LEN_AB"),
            ),
            SegmentElement(
                id="s_AC",
                from_point="p_A",
                to_point="p_C",
                label="4 cm",
                bindings=("AC", "LEN_AC"),
            ),
            SegmentElement(
                id="s_BC", from_point="p_B", to_point="p_C", label="?", bindings=("BC",)
            ),
            RightAngleMarkerElement(
                id="ram_RA_A",
                vertex="p_A",
                arm1="s_BC",
                arm2="s_AC",
                bindings=("RA_A",),
            ),
        )
    )

    res = validator.validate_spec(invalid_spec, data, req)
    assert res.is_valid is False
    assert any(
        "arm1 's_BC' does not connect to vertex 'p_A'" in f for f in res.findings
    )


@pytest.mark.asyncio
async def test_stem_visual_pipeline_stage_results():
    pipeline = StemVisualPipeline()
    snapshot = make_valid_snapshot()

    res = await pipeline.run_pipeline(snapshot, policy=VisualPolicy.REQUIRED)

    assert res.is_successful is True
    assert res.status == VisualStatus.SPEC_GENERATED
    assert res.necessity == Necessity.REQUIRED
    assert res.is_required is True
    assert res.failed_stage is None
    assert res.gate_id is None


def test_p1_g5_rejects_out_of_bounds_coordinates():
    """P1 Item 3: SpecValidator must reject points placed far outside viewport bounds."""
    validator = DefaultSpecValidator()
    data = make_sample_problem_data()
    req = (
        DefaultRequirementBuilder()
        .build_requirement(data, policy=VisualPolicy.AUTO)
        .requirement
    )

    spec_out_of_bounds = VisualSpec(
        elements=(
            PointElement(id="p_A", x=9999.0, y=9999.0, label="A"),
            PointElement(id="p_B", x=100.0, y=150.0, label="B"),
            PointElement(id="p_C", x=500.0, y=450.0, label="C"),
            SegmentElement(
                id="s_AB",
                from_point="p_A",
                to_point="p_B",
                label="3 cm",
                bindings=("AB", "LEN_AB"),
            ),
            SegmentElement(
                id="s_AC",
                from_point="p_A",
                to_point="p_C",
                label="4 cm",
                bindings=("AC", "LEN_AC"),
            ),
            SegmentElement(
                id="s_BC", from_point="p_B", to_point="p_C", label="?", bindings=("BC",)
            ),
            RightAngleMarkerElement(
                id="ram_RA_A",
                vertex="p_A",
                arm1="s_AB",
                arm2="s_AC",
                bindings=("RA_A",),
            ),
        )
    )

    res = validator.validate_spec(spec_out_of_bounds, data, req)
    assert res.is_valid is False
    assert any("exceed viewport bounds" in f for f in res.findings)


def test_p1_g5_rejects_unbound_unknown_leakage():
    """P1 Item 4: SpecValidator must reject answer leakage even if bindings are omitted."""
    validator = DefaultSpecValidator()
    data = make_sample_problem_data()
    req = (
        DefaultRequirementBuilder()
        .build_requirement(data, policy=VisualPolicy.AUTO)
        .requirement
    )

    # Segment s_BC is unknown target BC, but sets label="5 cm" and empty bindings=()
    spec_leaking = VisualSpec(
        elements=(
            PointElement(id="p_A", x=100.0, y=450.0, label="A"),
            PointElement(id="p_B", x=100.0, y=150.0, label="B"),
            PointElement(id="p_C", x=500.0, y=450.0, label="C"),
            SegmentElement(
                id="s_AB",
                from_point="p_A",
                to_point="p_B",
                label="3 cm",
                bindings=("AB", "LEN_AB"),
            ),
            SegmentElement(
                id="s_AC",
                from_point="p_A",
                to_point="p_C",
                label="4 cm",
                bindings=("AC", "LEN_AC"),
            ),
            SegmentElement(
                id="s_BC", from_point="p_B", to_point="p_C", label="5 cm", bindings=()
            ),
            RightAngleMarkerElement(
                id="ram_RA_A",
                vertex="p_A",
                arm1="s_AB",
                arm2="s_AC",
                bindings=("RA_A",),
            ),
        )
    )

    res = validator.validate_spec(spec_leaking, data, req)
    assert res.is_valid is False
    assert any(
        "leakage" in f.lower() or "missing required semantic binding" in f.lower()
        for f in res.findings
    )


def test_p2_g5_correct_unit_parsing_mm():
    """P2 Item 5: SpecValidator must correctly parse 'mm' instead of truncating to 'm'."""
    validator = DefaultSpecValidator()
    data = ProblemData(
        schema_version="1.0",
        problem_version=1,
        domain="math.geometry2d",
        objects=(
            PointObject(id="A"),
            PointObject(id="B"),
            PointObject(id="C"),
            SegmentObject(id="AB", endpoints=("A", "B")),
            SegmentObject(id="AC", endpoints=("A", "C")),
            SegmentObject(id="BC", endpoints=("B", "C")),
            TriangleObject(id="ABC", vertices=("A", "B", "C")),
        ),
        constraints=(
            RightAngleConstraint(id="RA_A", vertex="A", arms=("AB", "AC")),
            LengthConstraint(id="LEN_AB", target="AB", value=3.0, unit="mm"),
            LengthConstraint(id="LEN_AC", target="AC", value=4.0, unit="mm"),
        ),
        unknowns=(ProblemUnknown(target="BC", quantity="length"),),
    )
    req = (
        DefaultRequirementBuilder()
        .build_requirement(data, policy=VisualPolicy.AUTO)
        .requirement
    )

    spec_mm = VisualSpec(
        elements=(
            PointElement(id="p_A", x=100.0, y=450.0, label="A", bindings=("A",)),
            PointElement(id="p_B", x=100.0, y=150.0, label="B", bindings=("B",)),
            PointElement(id="p_C", x=500.0, y=450.0, label="C", bindings=("C",)),
            SegmentElement(
                id="s_AB",
                from_point="p_A",
                to_point="p_B",
                label="3 mm",
                bindings=("AB", "LEN_AB"),
            ),
            SegmentElement(
                id="s_AC",
                from_point="p_A",
                to_point="p_C",
                label="4 mm",
                bindings=("AC", "LEN_AC"),
            ),
            SegmentElement(
                id="s_BC", from_point="p_B", to_point="p_C", label="?", bindings=("BC",)
            ),
            RightAngleMarkerElement(
                id="ram_RA_A",
                vertex="p_A",
                arm1="s_AB",
                arm2="s_AC",
                bindings=("RA_A",),
            ),
        )
    )

    res = validator.validate_spec(spec_mm, data, req)
    assert res.is_valid is True
