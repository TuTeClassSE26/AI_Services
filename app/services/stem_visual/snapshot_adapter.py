"""Snapshot Adapter implementing G1 Snapshot Eligibility Gate and DTO mappings."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence

from app.schemas.assignment_generation import (
    GeneratedEssay,
    GeneratedMcq,
    GeneratedQuestion,
    GeneratedTrueFalse,
    QuestionKind,
    VerificationStatus,
)
from app.schemas.stem_visual import (
    FinalQuestionSnapshot,
    SnapshotMcqChoice,
    SnapshotSemanticCheckpoint,
    SnapshotSolutionMethod,
    SnapshotTrueFalseStatement,
)
from app.services.stem_visual_stages import (
    SnapshotAdapterProtocol,
    SnapshotEligibilityResult,
)


def compute_canonical_snapshot_hash(snapshot: FinalQuestionSnapshot) -> str:
    """Compute deterministic SHA-256 canonical hash of a FinalQuestionSnapshot."""
    canonical_payload = {
        "jobId": snapshot.job_id,
        "sequence": snapshot.sequence,
        "questionVersion": snapshot.question_version,
        "backendQuestionId": snapshot.backend_question_id,
        "questionType": str(snapshot.question_type),
        "stem": snapshot.stem,
        "choices": [c.model_dump(by_alias=True) for c in snapshot.choices],
        "correctLabels": list(snapshot.correct_labels),
        "statements": [s.model_dump(by_alias=True) for s in snapshot.statements],
        "solutionMethod": (
            snapshot.solution_method.model_dump(by_alias=True)
            if snapshot.solution_method
            else None
        ),
        "finalAnswer": snapshot.final_answer,
        "solution": snapshot.solution,
        "verificationStatus": str(snapshot.verification_status),
    }
    if snapshot.figure_source is not None or snapshot.visual_role != "none":
        canonical_payload["figureSource"] = snapshot.figure_source
        canonical_payload["visualRole"] = snapshot.visual_role
    if snapshot.teacher_verification is not None:
        canonical_payload["teacherVerification"] = (
            snapshot.teacher_verification.model_dump(by_alias=True, mode="json")
        )
    encoded = json.dumps(canonical_payload, sort_keys=True, ensure_ascii=False).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


def map_generated_mcq_to_snapshot(
    mcq: GeneratedMcq,
    job_id: str,
    question_version: int = 1,
    backend_question_id: str | None = None,
) -> FinalQuestionSnapshot:
    """Map GeneratedMcq schema to immutable FinalQuestionSnapshot with computed canonical hash."""
    choices = tuple(
        SnapshotMcqChoice(label=c.label, content=c.content) for c in mcq.choices
    )
    draft = FinalQuestionSnapshot(
        job_id=job_id,
        sequence=mcq.sequence,
        question_version=question_version,
        backend_question_id=backend_question_id,
        question_type=mcq.question_type,
        stem=mcq.stem,
        choices=choices,
        correct_labels=tuple(mcq.correct_labels),
        solution=mcq.solution,
        verification_status=mcq.verification_status,
        reject_reasons=tuple(mcq.reject_reasons),
        snapshot_hash="temp_hash",
    )
    computed_hash = compute_canonical_snapshot_hash(draft)
    return FinalQuestionSnapshot(
        job_id=job_id,
        sequence=mcq.sequence,
        question_version=question_version,
        backend_question_id=backend_question_id,
        question_type=mcq.question_type,
        stem=mcq.stem,
        choices=choices,
        correct_labels=tuple(mcq.correct_labels),
        solution=mcq.solution,
        verification_status=mcq.verification_status,
        reject_reasons=tuple(mcq.reject_reasons),
        snapshot_hash=computed_hash,
    )


def map_generated_true_false_to_snapshot(
    tf: GeneratedTrueFalse,
    job_id: str,
    question_version: int = 1,
    backend_question_id: str | None = None,
) -> FinalQuestionSnapshot:
    """Map GeneratedTrueFalse schema to immutable FinalQuestionSnapshot with computed canonical hash."""
    statements = tuple(
        SnapshotTrueFalseStatement(
            id=st.id,
            content=st.content,
            is_correct=st.is_correct,
            model_is_correct=st.model_is_correct,
        )
        for st in tf.statements
    )
    draft = FinalQuestionSnapshot(
        job_id=job_id,
        sequence=tf.sequence,
        question_version=question_version,
        backend_question_id=backend_question_id,
        question_type=tf.question_type,
        stem=tf.stem,
        statements=statements,
        solution=tf.solution,
        verification_status=tf.verification_status,
        reject_reasons=tuple(tf.reject_reasons),
        snapshot_hash="temp_hash",
    )
    computed_hash = compute_canonical_snapshot_hash(draft)
    return FinalQuestionSnapshot(
        job_id=job_id,
        sequence=tf.sequence,
        question_version=question_version,
        backend_question_id=backend_question_id,
        question_type=tf.question_type,
        stem=tf.stem,
        statements=statements,
        solution=tf.solution,
        verification_status=tf.verification_status,
        reject_reasons=tuple(tf.reject_reasons),
        snapshot_hash=computed_hash,
    )


def map_generated_essay_to_snapshot(
    essay: GeneratedEssay,
    job_id: str,
    question_version: int = 1,
    backend_question_id: str | None = None,
) -> FinalQuestionSnapshot:
    """Map GeneratedEssay schema to immutable FinalQuestionSnapshot with computed canonical hash."""
    checkpoints = tuple(
        SnapshotSemanticCheckpoint(
            step_order=cp.step_order,
            name=cp.name,
            expected_outcome=cp.expected_outcome,
            criteria=cp.criteria,
            max_score=cp.max_score,
            is_mandatory=cp.is_mandatory,
            relative_weight=cp.relative_weight,
        )
        for cp in essay.solution_method.checkpoints
    )
    solution_method = SnapshotSolutionMethod(
        method_id=essay.solution_method.method_id,
        method_name=essay.solution_method.method_name,
        is_primary=essay.solution_method.is_primary,
        checkpoints=checkpoints,
    )
    draft = FinalQuestionSnapshot(
        job_id=job_id,
        sequence=essay.sequence,
        question_version=question_version,
        backend_question_id=backend_question_id,
        question_type=essay.question_type,
        stem=essay.stem,
        solution_method=solution_method,
        final_answer=essay.final_answer,
        verification_status=essay.verification_status,
        reject_reasons=tuple(essay.reject_reasons),
        snapshot_hash="temp_hash",
    )
    computed_hash = compute_canonical_snapshot_hash(draft)
    return FinalQuestionSnapshot(
        job_id=job_id,
        sequence=essay.sequence,
        question_version=question_version,
        backend_question_id=backend_question_id,
        question_type=essay.question_type,
        stem=essay.stem,
        solution_method=solution_method,
        final_answer=essay.final_answer,
        verification_status=essay.verification_status,
        reject_reasons=tuple(essay.reject_reasons),
        snapshot_hash=computed_hash,
    )


def map_generated_question_to_snapshot(
    question: GeneratedQuestion,
    job_id: str,
    question_version: int = 1,
    backend_question_id: str | None = None,
) -> FinalQuestionSnapshot:
    """Polymorphic mapper converting any GeneratedQuestion variant to FinalQuestionSnapshot."""
    if isinstance(question, GeneratedMcq):
        snapshot = map_generated_mcq_to_snapshot(
            question, job_id, question_version, backend_question_id
        )
    elif isinstance(question, GeneratedTrueFalse):
        snapshot = map_generated_true_false_to_snapshot(
            question, job_id, question_version, backend_question_id
        )
    elif isinstance(question, GeneratedEssay):
        snapshot = map_generated_essay_to_snapshot(
            question, job_id, question_version, backend_question_id
        )
    else:
        raise TypeError(f"Unsupported question model type: {type(question)}")
    if question.figure_source is None and question.visual_role.value == "none":
        return snapshot
    with_figure = snapshot.model_copy(
        update={
            "figure_source": question.figure_source,
            "visual_role": question.visual_role.value,
        }
    )
    return with_figure.model_copy(
        update={"snapshot_hash": compute_canonical_snapshot_hash(with_figure)}
    )


def map_generated_questions_to_snapshots(
    questions: Sequence[GeneratedQuestion],
    assignment_job_id: str,
    backend_bindings: Mapping[int, tuple[str, int]],
) -> tuple[FinalQuestionSnapshot, ...]:
    """Map final questions by AI sequence to Backend-owned ID/version pairs.

    Input order is preserved for callers; identity never comes from list position.
    This adapter is called after Backend reserves identities, not by assignment v1.
    """
    sequences = [question.sequence for question in questions]
    if len(set(sequences)) != len(sequences):
        raise ValueError("Duplicate AI source sequence")
    if set(sequences) != set(backend_bindings):
        raise ValueError("Backend bindings must match every AI source sequence exactly")
    for question_id, version in backend_bindings.values():
        if not question_id.strip() or type(version) is not int or version < 1:
            raise ValueError(
                "Backend question identity/version must be explicit and valid"
            )
    ids = [identity[0] for identity in backend_bindings.values()]
    if len(set(ids)) != len(ids):
        raise ValueError("Backend question IDs must be unique within the assignment")
    return tuple(
        map_generated_question_to_snapshot(
            question,
            job_id=assignment_job_id,
            backend_question_id=backend_bindings[question.sequence][0],
            question_version=backend_bindings[question.sequence][1],
        )
        for question in questions
    )


class DefaultSnapshotAdapter(SnapshotAdapterProtocol):
    """Adapter verifying upstream question verification status and hash integrity."""

    def adapt_and_verify(
        self,
        snapshot: FinalQuestionSnapshot,
        expected_hash: str | None = None,
    ) -> SnapshotEligibilityResult:
        """Verify snapshot eligibility, upstream status, and canonical hash consistency."""
        # 1. Check upstream verification status
        teacher_confirmed = (
            snapshot.verification_status == VerificationStatus.NEEDS_REVIEW
            and snapshot.teacher_verification is not None
            and snapshot.teacher_verification.verified_by_user_id.int != 0
            and snapshot.question_version > 1
        )
        if (
            snapshot.verification_status != VerificationStatus.PASSED
            and not teacher_confirmed
        ):
            return SnapshotEligibilityResult(
                is_eligible=False,
                snapshot=snapshot,
                rejection_reason=f"Upstream question verification status is '{snapshot.verification_status}', expected 'PASSED'",
                detail_code="UPSTREAM_VERIFICATION_FAILED",
            )

        # 2. Check stem content
        if not snapshot.stem or not snapshot.stem.strip():
            return SnapshotEligibilityResult(
                is_eligible=False,
                snapshot=snapshot,
                rejection_reason="Final question snapshot contains empty stem",
                detail_code="EMPTY_QUESTION_STEM",
            )

        # 3. Check Question-Kind Completeness
        if snapshot.question_type == QuestionKind.MCQ:
            if len(snapshot.choices) < 2:
                return SnapshotEligibilityResult(
                    is_eligible=False,
                    snapshot=snapshot,
                    rejection_reason=f"MCQ snapshot requires at least 2 choices, got {len(snapshot.choices)}",
                    detail_code="QUESTION_DATA_INCOMPLETE",
                )
            if not snapshot.correct_labels:
                return SnapshotEligibilityResult(
                    is_eligible=False,
                    snapshot=snapshot,
                    rejection_reason="MCQ snapshot requires at least one correct label declaration",
                    detail_code="QUESTION_DATA_INCOMPLETE",
                )
            choice_labels = {c.label for c in snapshot.choices}
            for lbl in snapshot.correct_labels:
                if lbl not in choice_labels:
                    return SnapshotEligibilityResult(
                        is_eligible=False,
                        snapshot=snapshot,
                        rejection_reason=f"MCQ correct label '{lbl}' does not match any choice label",
                        detail_code="QUESTION_DATA_INCOMPLETE",
                    )
        elif snapshot.question_type == QuestionKind.TRUE_FALSE:
            if not snapshot.statements:
                return SnapshotEligibilityResult(
                    is_eligible=False,
                    snapshot=snapshot,
                    rejection_reason="True/False snapshot requires at least one statement",
                    detail_code="QUESTION_DATA_INCOMPLETE",
                )
        elif snapshot.question_type == QuestionKind.ESSAY:
            if not (
                snapshot.solution or snapshot.final_answer or snapshot.solution_method
            ):
                return SnapshotEligibilityResult(
                    is_eligible=False,
                    snapshot=snapshot,
                    rejection_reason="Essay snapshot requires solution text, final answer, or solution method checkpoints",
                    detail_code="QUESTION_DATA_INCOMPLETE",
                )

        # 4. Compute canonical hash and verify self-declared snapshot_hash
        computed_hash = compute_canonical_snapshot_hash(snapshot)
        if snapshot.snapshot_hash != computed_hash:
            return SnapshotEligibilityResult(
                is_eligible=False,
                snapshot=snapshot,
                canonical_hash=computed_hash,
                rejection_reason=f"Snapshot self-declared hash '{snapshot.snapshot_hash}' does not match computed canonical hash '{computed_hash}'",
                detail_code="QUESTION_DATA_REVISION_MISMATCH",
            )

        # 5. Verify against expected_hash if provided
        if expected_hash and expected_hash != computed_hash:
            return SnapshotEligibilityResult(
                is_eligible=False,
                snapshot=snapshot,
                canonical_hash=computed_hash,
                rejection_reason=f"Canonical snapshot hash mismatch: expected '{expected_hash}', computed '{computed_hash}'",
                detail_code="QUESTION_DATA_REVISION_MISMATCH",
            )

        return SnapshotEligibilityResult(
            is_eligible=True,
            snapshot=snapshot,
            canonical_hash=computed_hash,
        )
