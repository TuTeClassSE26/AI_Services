"""Unit tests for Problem Extractor and G3 Problem Validator."""

import pytest
from app.schemas.assignment_generation import QuestionKind, VerificationStatus
from app.schemas.stem_visual import (
    FinalQuestionSnapshot,
    LengthConstraint,
    PointObject,
    ProblemData,
    ProblemUnknown,
    RightAngleConstraint,
    SegmentObject,
    SnapshotMcqChoice,
    TriangleObject,
)
from app.services.stem_visual.problem_extractor import RuleBasedProblemExtractor
from app.services.stem_visual.problem_validator import DefaultProblemValidator
from app.services.stem_visual.snapshot_adapter import compute_canonical_snapshot_hash


def make_snapshot(
    stem: str,
    final_answer: str = "",
    choices: tuple[SnapshotMcqChoice, ...] = (),
    correct_labels: tuple[str, ...] = (),
) -> FinalQuestionSnapshot:
    draft = FinalQuestionSnapshot(
        job_id="job_test_300",
        sequence=1,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem=stem,
        choices=choices,
        correct_labels=correct_labels,
        final_answer=final_answer,
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="temp",
    )
    correct_hash = compute_canonical_snapshot_hash(draft)
    return FinalQuestionSnapshot(
        job_id="job_test_300",
        sequence=1,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem=stem,
        choices=choices,
        correct_labels=correct_labels,
        final_answer=final_answer,
        verification_status=VerificationStatus.PASSED,
        snapshot_hash=correct_hash,
    )


@pytest.mark.asyncio
async def test_problem_extraction_right_triangle():
    extractor = RuleBasedProblemExtractor()
    snap = make_snapshot(
        "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính độ dài cạnh BC."
    )

    res = await extractor.extract_problem_data(snap)
    assert res.is_successful is True
    data = res.candidate_data
    assert data is not None

    obj_ids = {o.id for o in data.objects}
    assert {"A", "B", "C", "AB", "AC", "BC", "ABC"}.issubset(obj_ids)


@pytest.mark.asyncio
async def test_problem_extraction_rejects_missing_givens():
    extractor = RuleBasedProblemExtractor()
    # Missing given length data
    snap = make_snapshot("Cho tam giác ABC vuông tại A. Tính độ dài cạnh BC.")

    res = await extractor.extract_problem_data(snap)
    assert res.is_successful is False
    assert res.detail_code == "UNSUPPORTED_VISUAL_SCOPE"


@pytest.mark.asyncio
async def test_problem_extraction_rejects_missing_unit():
    extractor = RuleBasedProblemExtractor()
    snap = make_snapshot("Cho tam giác ABC vuông tại A có AB = 3, AC = 4. Tính BC.")

    res = await extractor.extract_problem_data(snap)
    assert res.is_successful is False
    assert res.detail_code == "INVALID_GIVEN_QUANTITY"


@pytest.mark.asyncio
async def test_problem_extraction_rejects_duplicate_given_targets():
    extractor = RuleBasedProblemExtractor()
    # Segment AB given twice
    snap = make_snapshot(
        "Cho tam giác ABC vuông tại A có AB = 3 cm, AB = 4 cm. Tính BC."
    )

    res = await extractor.extract_problem_data(snap)
    assert res.is_successful is False
    assert res.detail_code == "PROBLEM_EXTRACTION_AMBIGUOUS"


def test_problem_validator_valid_data():
    validator = DefaultProblemValidator()
    snap = make_snapshot(
        "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 0.04 m. Tính BC.",
        final_answer="5 cm",
    )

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
            RightAngleConstraint(id="ra1", vertex="A", arms=("AB", "AC")),
            LengthConstraint(id="c1", target="AB", value=3.0, unit="cm"),
            LengthConstraint(id="c2", target="AC", value=0.04, unit="m"),
        ),
        unknowns=(ProblemUnknown(target="BC", quantity="length"),),
    )

    res = validator.validate_problem(snap, data)
    assert res.is_valid is True
    assert res.canonical_hash != ""


def test_problem_validator_detects_missing_target_segment():
    validator = DefaultProblemValidator()
    snap = make_snapshot("Cho tam giác...")

    data = ProblemData(
        schema_version="1.0",
        problem_version=1,
        domain="math.geometry2d",
        objects=(
            PointObject(id="A"),
            SegmentObject(id="AB", endpoints=("A", "B")),
        ),
        constraints=(
            LengthConstraint(id="c1", target="MISSING", value=3.0, unit="cm"),
        ),
    )

    res = validator.validate_problem(snap, data)
    assert res.is_valid is False
    assert any("references non-existent segment" in f for f in res.findings)


# --- Adversarial Tests for P1 & P2 Gate Correctness ---


def test_p1_g3_cross_verification_fails_on_altered_facts():
    """P1 Item 1: G3 validator must reject candidate data whose facts don't match snapshot stem."""
    validator = DefaultProblemValidator()
    # Stem says AB = 3 cm
    snap = make_snapshot(
        "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC."
    )

    # Candidate data has AB = 999 cm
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
            RightAngleConstraint(id="ra1", vertex="A", arms=("AB", "AC")),
            LengthConstraint(id="c1", target="AB", value=999.0, unit="cm"),
            LengthConstraint(id="c2", target="AC", value=4.0, unit="cm"),
        ),
        unknowns=(ProblemUnknown(target="BC", quantity="length"),),
    )

    res = validator.validate_problem(snap, data)
    assert res.is_valid is False
    assert any("does not match snapshot stem fact" in f for f in res.findings)


@pytest.mark.asyncio
async def test_p1_extractor_rejects_conflicting_and_invalid_templates():
    """P1 Item 2: Extractor must reject conflicting edges, hypotenuse given, multiple right angles, and multiple targets."""
    extractor = RuleBasedProblemExtractor()

    # Conflicting edge declaration AB = 3 and AB = 9
    snap1 = make_snapshot(
        "Cho tam giác ABC vuông tại A có AB = 3 cm, AB = 9 cm, AC = 4 cm. Tính BC."
    )
    res1 = await extractor.extract_problem_data(snap1)
    assert res1.is_successful is False

    # Given hypotenuse BC = 2 cm instead of leg
    snap2 = make_snapshot(
        "Cho tam giác ABC vuông tại A có AB = 3 cm, BC = 2 cm. Tính AC."
    )
    res2 = await extractor.extract_problem_data(snap2)
    assert res2.is_successful is False

    # Multiple right angle vertices
    snap3 = make_snapshot(
        "Cho tam giác ABC vuông tại A và vuông tại B có AB = 3 cm, AC = 4 cm. Tính BC."
    )
    res3 = await extractor.extract_problem_data(snap3)
    assert res3.is_successful is False

    # Multiple target unknowns (BC and AB)
    snap4 = make_snapshot(
        "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính BC, AB."
    )
    res4 = await extractor.extract_problem_data(snap4)
    assert res4.is_successful is False
