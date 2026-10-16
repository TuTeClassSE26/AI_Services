"""Comprehensive unit tests for STEM Visual schemas, boundary constraints, and contracts."""

import pytest
from app.schemas.assignment_generation import (
    QuestionKind,
    TeacherRequest,
    VerificationStatus,
)
from app.schemas.stem_visual import (
    ArtifactRef,
    FinalQuestionSnapshot,
    LengthConstraint,
    PointElement,
    ProblemData,
    RightAngleMarkerElement,
    SegmentElement,
    SnapshotMcqChoice,
    SnapshotSemanticCheckpoint,
    SnapshotSolutionMethod,
    SourceVisualIdentity,
    VisualGenerationCompleted,
    VisualGenerationDecided,
    VisualGenerationRequested,
    VisualPolicy,
    VisualResultManifest,
    VisualSpec,
    VisualStatus,
    VisualVerificationReport,
)
from pydantic import ValidationError

VALID_SHA256 = "a" * 64


def test_assignment_v1_contract_untouched():
    """Verify that TeacherRequest and Assignment schemas remain unchanged."""
    req_data = {
        "subject": "Toán",
        "grade": 10,
        "topics": ["Hình học 10"],
        "question_count": 1,
        "question_distribution": {"mcq": 1, "true_false": 0, "essay": 0},
        "difficulty_distribution": {"easy": 0.5, "medium": 0.5, "hard": 0.0},
        "total_score": 10.0,
    }
    req = TeacherRequest.model_validate(req_data)
    dumped = req.model_dump(by_alias=True)

    assert "visualPolicy" not in dumped
    assert "visual_policy" not in dumped


def test_strict_validation_rejects_extra_fields():
    """Verify extra='forbid' applies recursively to child models."""
    with pytest.raises(ValidationError) as exc:
        ProblemData.model_validate(
            {
                "domain": "math.geometry2d",
                "objects": [
                    {
                        "id": "A",
                        "type": "point",
                        "script": "ignored_payload",
                    }
                ],
            }
        )
    assert "extra_forbidden" in str(
        exc.value
    ) or "Extra inputs are not permitted" in str(exc.value)


def test_unsupported_primitive_rejected():
    """Verify discriminated union rejects unsupported types."""
    with pytest.raises(ValidationError):
        ProblemData.model_validate(
            {
                "domain": "math.geometry2d",
                "objects": [{"id": "obj1", "type": "unsupported_primitive"}],
            }
        )


def test_restricted_visual_spec_validation():
    """Verify VisualSpec requires typed elements and viewport layout."""
    spec = VisualSpec(
        elements=(
            PointElement(id="pA", x=0.0, y=0.0, label="A"),
            SegmentElement(id="sAB", from_point="pA", to_point="pB"),
            RightAngleMarkerElement(id="rA", vertex="pA", arm1="sAB", arm2="sAC"),
        )
    )
    assert len(spec.elements) == 3
    assert spec.elements[0].type == "point"

    # Reject executable or untyped script elements
    with pytest.raises(ValidationError):
        VisualSpec.model_validate(
            {
                "elements": [{"id": "sc1", "type": "script", "code": "alert(1)"}],
            }
        )


def test_final_question_snapshot_deep_immutability():
    """Verify FinalQuestionSnapshot, SolutionMethod, and nested DTOs are deeply immutable (frozen tuples)."""
    snapshot = FinalQuestionSnapshot(
        job_id="job_123",
        sequence=1,
        question_version=1,
        backend_question_id="q_backend_99",
        question_type=QuestionKind.ESSAY,
        stem="Cho tam giác ABC...",
        solution_method=SnapshotSolutionMethod(
            method_id="M01",
            method_name="Cách 1",
            is_primary=True,
            checkpoints=(
                SnapshotSemanticCheckpoint(
                    step_order=1,
                    name="Bước 1",
                    expected_outcome="Outcome...",
                    max_score=2.0,
                ),
            ),
        ),
        choices=(SnapshotMcqChoice(label="A", content="3 cm"),),
        correct_labels=("A",),
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="snap_hash_1",
    )

    # Direct mutation attempt
    with pytest.raises((TypeError, ValidationError)):
        snapshot.stem = "Stem mới"  # type: ignore[misc]

    # Nested choice mutation attempt
    with pytest.raises((TypeError, AttributeError, ValidationError)):
        snapshot.choices[0].content = "changed"  # type: ignore[misc]

    # Nested solution_method mutation attempt
    with pytest.raises((TypeError, AttributeError, ValidationError)):
        snapshot.solution_method.method_name = "New Method"  # type: ignore[misc]

    # Nested checkpoint mutation attempt
    with pytest.raises((TypeError, AttributeError, ValidationError)):
        snapshot.solution_method.checkpoints[0].name = "New Step"  # type: ignore[misc]

    # Tuple append/mutation attempt
    with pytest.raises((TypeError, AttributeError)):
        snapshot.correct_labels.append("B")  # type: ignore[attr-defined]


def test_manifest_rejects_duplicate_gate_reports():
    """Verify VisualResultManifest rejects duplicate gate IDs even if one passed and one failed."""
    reports = (
        VisualVerificationReport(
            passed=True, gate_id="G7", findings=["Readability OK"]
        ),
        VisualVerificationReport(
            passed=True, gate_id="G8", findings=["Consistency OK"]
        ),
        VisualVerificationReport(passed=True, gate_id="G9", findings=["No leakage"]),
        VisualVerificationReport(
            passed=False, gate_id="G9", findings=["Leakage detected"]
        ),
    )
    with pytest.raises(ValidationError) as exc:
        VisualResultManifest(
            visual_id="vis_001",
            visual_version=1,
            question_snapshot_hash="snap_123",
            input_hash="in_hash_123",
            status=VisualStatus.REVIEW_REQUIRED,
            output_ref=ArtifactRef(
                object_key="key",
                mime_type="image/svg+xml",
                checksum_sha256=VALID_SHA256,
            ),
            verification_reports=reports,
        )
    assert "Duplicate verification report for gate 'G9'" in str(exc.value)


def test_manifest_requires_mandatory_passed_gates():
    """Verify REVIEW_REQUIRED manifest fails if G7, G8, or G9 are missing or failed."""
    reports = [
        VisualVerificationReport(
            passed=True, gate_id="G7", findings=["Readability OK"]
        ),
        VisualVerificationReport(
            passed=True, gate_id="G8", findings=["Consistency OK"]
        ),
    ]
    # Missing G9
    with pytest.raises(ValidationError) as exc:
        VisualResultManifest(
            visual_id="vis_001",
            visual_version=1,
            question_snapshot_hash="snap_123",
            input_hash="in_hash_123",
            status=VisualStatus.REVIEW_REQUIRED,
            output_ref=ArtifactRef(
                object_key="key",
                mime_type="image/svg+xml",
                checksum_sha256=VALID_SHA256,
            ),
            verification_reports=tuple(reports),
        )
    assert "mandatory gates: ['G9']" in str(exc.value)

    # G9 present but failed
    reports.append(
        VisualVerificationReport(passed=False, gate_id="G9", findings=["Answer leaked"])
    )
    with pytest.raises(ValidationError) as exc:
        VisualResultManifest(
            visual_id="vis_001",
            visual_version=1,
            question_snapshot_hash="snap_123",
            input_hash="in_hash_123",
            status=VisualStatus.REVIEW_REQUIRED,
            output_ref=ArtifactRef(
                object_key="key",
                mime_type="image/svg+xml",
                checksum_sha256=VALID_SHA256,
            ),
            verification_reports=tuple(reports),
        )
    assert "mandatory gates: ['G9']" in str(exc.value)

    # G9 passed -> Valid
    reports[-1] = VisualVerificationReport(
        passed=True, gate_id="G9", findings=["No leakage"]
    )
    manifest = VisualResultManifest(
        visual_id="vis_001",
        visual_version=1,
        question_snapshot_hash="snap_123",
        input_hash="in_hash_123",
        status=VisualStatus.REVIEW_REQUIRED,
        output_ref=ArtifactRef(
            object_key="key", mime_type="image/svg+xml", checksum_sha256=VALID_SHA256
        ),
        verification_reports=tuple(reports),
    )
    assert manifest.status == VisualStatus.REVIEW_REQUIRED


def test_completed_event_rejects_non_review_required_status():
    """Verify VisualGenerationCompleted only accepts REVIEW_REQUIRED status."""
    for status in [VisualStatus.PENDING, VisualStatus.FAILED, VisualStatus.RENDERING]:
        manifest = VisualResultManifest(
            visual_id="vis_001",
            visual_version=1,
            question_snapshot_hash="snap_123",
            input_hash="in_hash_123",
            status=status,
            error_code="SOME_CODE" if status == VisualStatus.FAILED else None,
        )
        with pytest.raises(ValidationError) as exc:
            VisualGenerationCompleted(manifest=manifest)
        assert "VisualGenerationCompleted cannot carry manifest status" in str(
            exc.value
        )


def test_boundary_and_finite_number_checks():
    """Verify NaN, Infinity, negative dimensions, and bad SHA256 are rejected."""
    # NaN coordinate
    with pytest.raises(ValidationError):
        PointElement(id="p1", x=float("nan"), y=0.0)

    # Infinity length
    with pytest.raises(ValidationError):
        LengthConstraint(id="c1", target="AB", value=float("inf"))

    # Invalid SHA256
    with pytest.raises(ValidationError):
        ArtifactRef(object_key="k", mime_type="m", checksum_sha256="bad_sha")

    # Negative dimensions
    with pytest.raises(ValidationError):
        ArtifactRef(
            object_key="k",
            mime_type="m",
            checksum_sha256=VALID_SHA256,
            dimensions=(-100, 200),
        )


def test_standalone_requested_exactly_one_snapshot_source():
    """Verify VisualGenerationRequested tests all 4 snapshot source scenarios."""
    snapshot = FinalQuestionSnapshot(
        job_id="job_123",
        sequence=1,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem="Stem...",
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="hash_1",
    )
    artifact_ref = ArtifactRef(
        object_key="key", mime_type="application/json", checksum_sha256=VALID_SHA256
    )

    # 1. Missing both -> Exception
    with pytest.raises(ValidationError) as exc1:
        VisualGenerationRequested(idempotency_key="idemp_1")
    assert "requires either question_snapshot or snapshot_artifact_ref" in str(
        exc1.value
    )

    # 2. Both present -> Exception
    with pytest.raises(ValidationError) as exc2:
        VisualGenerationRequested(
            idempotency_key="idemp_1",
            question_snapshot=snapshot,
            snapshot_artifact_ref=artifact_ref,
        )
    assert "cannot specify both question_snapshot and snapshot_artifact_ref" in str(
        exc2.value
    )

    # 3. Only inline snapshot -> Valid
    req1 = VisualGenerationRequested(
        idempotency_key="idemp_1",
        question_snapshot=snapshot,
        visual_policy=VisualPolicy.OFF,
        source_visual=SourceVisualIdentity(
            source_visual_id="vis_prev", source_visual_version=2
        ),
    )
    assert req1.question_snapshot is not None
    assert req1.snapshot_artifact_ref is None

    # 4. Only artifact ref -> Valid
    req2 = VisualGenerationRequested(
        idempotency_key="idemp_2",
        snapshot_artifact_ref=artifact_ref,
        visual_policy=VisualPolicy.REQUIRED,
    )
    assert req2.question_snapshot is None
    assert req2.snapshot_artifact_ref is not None


def test_visual_generation_decided_event():
    """Verify VisualGenerationDecided accepts non-artifact decision outcomes and rejects invalid ones."""
    # Valid decision statuses
    for status in [
        VisualStatus.NOT_REQUIRED,
        VisualStatus.DISABLED,
        VisualStatus.UNSUPPORTED,
        VisualStatus.BLOCKED_BY_QUESTION,
        VisualStatus.STALE,
    ]:
        event = VisualGenerationDecided(
            question_snapshot_hash="hash_123",
            question_version=1,
            status=status,
            decision_reason="Visual not required for algebra question",
        )
        assert event.status == status

    # Invalid status for Decided event (e.g., REVIEW_REQUIRED, FAILED, or REMOVED which belongs to Backend)
    for invalid_status in [
        VisualStatus.REVIEW_REQUIRED,
        VisualStatus.FAILED,
        VisualStatus.REMOVED,
    ]:
        with pytest.raises(ValidationError) as exc:
            VisualGenerationDecided(
                question_snapshot_hash="hash_123",
                question_version=1,
                status=invalid_status,
                decision_reason="Invalid status for decided",
            )
        assert "is not a valid non-artifact decision status" in str(exc.value)


def test_camelcase_round_trip():
    """Verify APIModel camelCase serialization and deserialization."""
    snapshot = FinalQuestionSnapshot(
        job_id="job_123",
        sequence=1,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem="Stem...",
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="hash_1",
    )
    req = VisualGenerationRequested(
        idempotency_key="idemp_1",
        question_snapshot=snapshot,
        visual_policy=VisualPolicy.REQUIRED,
    )
    dumped = req.model_dump(by_alias=True)
    assert "questionSnapshot" in dumped
    assert "idempotencyKey" in dumped
    assert dumped["visualPolicy"] == "required"

    restored = VisualGenerationRequested.model_validate(dumped)
    assert restored.idempotency_key == "idemp_1"
    assert restored.visual_policy == VisualPolicy.REQUIRED
