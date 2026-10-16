"""Unit tests for G1 Snapshot Adapter and DTO mapping."""

from datetime import UTC, datetime
from uuid import uuid4

from app.schemas.assignment_generation import (
    Difficulty,
    GeneratedEssay,
    GeneratedMcq,
    McqChoice,
    QuestionKind,
    SolutionMethod,
    VerificationStatus,
)
from app.schemas.stem_visual import (
    FinalQuestionSnapshot,
    SnapshotMcqChoice,
    TeacherVerification,
)
from app.services.stem_visual.snapshot_adapter import (
    DefaultSnapshotAdapter,
    compute_canonical_snapshot_hash,
    map_generated_mcq_to_snapshot,
    map_generated_question_to_snapshot,
)


def make_valid_snapshot(
    verification_status: VerificationStatus = VerificationStatus.PASSED,
    stem: str = "Cho tam giác ABC vuông tại A có AB = 3 cm, AC = 4 cm. Tính độ dài cạnh BC.",
) -> FinalQuestionSnapshot:
    draft = FinalQuestionSnapshot(
        job_id="job_test_100",
        sequence=1,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem=stem,
        choices=(
            SnapshotMcqChoice(label="A", content="5 cm"),
            SnapshotMcqChoice(label="B", content="6 cm"),
        ),
        correct_labels=("A",),
        verification_status=verification_status,
        snapshot_hash="temp",
    )
    correct_hash = compute_canonical_snapshot_hash(draft)
    return FinalQuestionSnapshot(
        job_id="job_test_100",
        sequence=1,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem=stem,
        choices=(
            SnapshotMcqChoice(label="A", content="5 cm"),
            SnapshotMcqChoice(label="B", content="6 cm"),
        ),
        correct_labels=("A",),
        verification_status=verification_status,
        snapshot_hash=correct_hash,
    )


def test_snapshot_adapter_valid_passed_question():
    adapter = DefaultSnapshotAdapter()
    snapshot = make_valid_snapshot()

    res = adapter.adapt_and_verify(snapshot)
    assert res.is_eligible is True
    assert res.canonical_hash != ""
    assert res.rejection_reason is None


def test_snapshot_adapter_rejects_unverified_question():
    adapter = DefaultSnapshotAdapter()
    draft = make_valid_snapshot(verification_status=VerificationStatus.NEEDS_REVIEW)

    res = adapter.adapt_and_verify(draft)
    assert res.is_eligible is False
    assert res.detail_code == "UPSTREAM_VERIFICATION_FAILED"


def test_teacher_confirmation_allows_only_the_bound_revision():
    adapter = DefaultSnapshotAdapter()
    original = make_valid_snapshot(VerificationStatus.NEEDS_REVIEW)
    attestation = TeacherVerification(
        verified_by_user_id=uuid4(), verified_at=datetime.now(UTC)
    )
    draft = original.model_copy(
        update={
            "question_version": 3,
            "teacher_verification": attestation,
        }
    )
    confirmed = draft.model_copy(
        update={"snapshot_hash": compute_canonical_snapshot_hash(draft)}
    )
    assert adapter.adapt_and_verify(confirmed).is_eligible is True
    assert adapter.adapt_and_verify(draft).is_eligible is False


def test_snapshot_adapter_rejects_empty_stem():
    adapter = DefaultSnapshotAdapter()
    snapshot = make_valid_snapshot(stem="   ")

    res = adapter.adapt_and_verify(snapshot)
    assert res.is_eligible is False
    assert res.detail_code == "EMPTY_QUESTION_STEM"


def test_snapshot_adapter_rejects_wrong_declared_hash_by_default():
    adapter = DefaultSnapshotAdapter()
    snapshot = FinalQuestionSnapshot(
        job_id="job_test_100",
        sequence=1,
        question_version=1,
        question_type=QuestionKind.MCQ,
        stem="Cho tam giác ABC...",
        choices=(
            SnapshotMcqChoice(label="A", content="5 cm"),
            SnapshotMcqChoice(label="B", content="6 cm"),
        ),
        correct_labels=("A",),
        verification_status=VerificationStatus.PASSED,
        snapshot_hash="wrong_declared_hash",
    )

    res = adapter.adapt_and_verify(snapshot)
    assert res.is_eligible is False
    assert res.detail_code == "QUESTION_DATA_REVISION_MISMATCH"
    assert "self-declared hash" in res.rejection_reason


def test_snapshot_adapter_dto_mapping_generated_mcq():
    mcq = GeneratedMcq(
        sequence=1,
        stem="Cho tam giác ABC vuông tại A...",
        difficulty=Difficulty.EASY,
        score=1.0,
        verification_status=VerificationStatus.PASSED,
        choices=[
            McqChoice(label="A", content="5 cm"),
            McqChoice(label="B", content="6 cm"),
        ],
        correct_labels=["A"],
        solution="BC = 5 cm",
    )
    snapshot = map_generated_mcq_to_snapshot(mcq, job_id="job_mcq_10")
    adapter = DefaultSnapshotAdapter()
    res = adapter.adapt_and_verify(snapshot)
    assert res.is_eligible is True
    assert snapshot.snapshot_hash == res.canonical_hash


def test_snapshot_adapter_dto_mapping_generated_essay():
    essay = GeneratedEssay(
        sequence=2,
        stem="Cho tam giác ABC vuông tại A...",
        difficulty=Difficulty.MEDIUM,
        score=2.0,
        verification_status=VerificationStatus.PASSED,
        solution_method=SolutionMethod(
            method_id="M1",
            method_name="Pythagoras",
            is_primary=True,
            checkpoints=[],
        ),
        final_answer="BC = 5 cm",
    )
    snapshot = map_generated_question_to_snapshot(essay, job_id="job_essay_20")
    adapter = DefaultSnapshotAdapter()
    res = adapter.adapt_and_verify(snapshot)
    assert res.is_eligible is True
    assert snapshot.question_type == QuestionKind.ESSAY
