"""Unit tests for AI Essay Grading Pydantic schemas, contracts, and stage protocols."""

import pytest
from app.api.v1.essay_grading import IngestOfficialRubricRequest
from app.schemas.essay_grading import (
    AllowedUsage,
    ChunkType,
    EssayGradingResult,
    ExtractedStudentStep,
    GradingAuditTrace,
    KeyStep,
    KnowledgeChunk,
    KnowledgeDocument,
    ReferenceKnowledge,
    ReferenceStatus,
    ReviewRiskLevel,
    ReviewStatus,
    RubricItem,
    SolutionMethod,
    SourceType,
    StepEvaluation,
    StepEvaluationStatus,
    StudentWorkExtraction,
    TeacherGradingFeedback,
    VerifierType,
)
from app.services.essay_grading_stages import (
    ContextBudgetBuilderProtocol,
    DeterministicRubricScorerProtocol,
    HybridDiversityRetrieverProtocol,
    KnowledgeIngestionProtocol,
    KnowledgeQualityGateProtocol,
    LLMAdjudicatorProtocol,
    LLMReferenceResolverProtocol,
    MethodMatchResult,
    QualityGateResult,
    QueryClassification,
    QueryClassifierProtocol,
    RiskEvaluatorProtocol,
    SolutionPathMatcherProtocol,
    StepAlignerProtocol,
    StepAlignment,
    StudentWorkExtractorProtocol,
    VerificationOutcome,
    VerifierRouterProtocol,
)
from pydantic import ValidationError


def test_knowledge_document_governance_defaults() -> None:
    """Verify that unverified public web documents default to restricted usage."""
    doc = KnowledgeDocument(
        id="doc-001",
        title="Giải Toán 10 VietJack",
        source_name="VietJack",
    )
    assert doc.source_type == SourceType.PUBLIC_WEB
    assert doc.allowed_usage == AllowedUsage.UNKNOWN
    assert doc.review_status == ReviewStatus.UNREVIEWED
    assert doc.verified_by_teacher is False
    assert doc.source_quality_rank == 4

    # CamelCase serialization test
    payload = doc.model_dump(by_alias=True)
    assert "sourceType" in payload
    assert "allowedUsage" in payload
    assert "reviewStatus" in payload


def test_knowledge_document_validation_errors() -> None:
    """Verify that invalid rank or missing id raises ValidationError."""
    with pytest.raises(ValidationError):
        KnowledgeDocument(
            id="",
            title="Title",
            source_name="Source",
            source_quality_rank=6,  # max is 5
        )


def test_knowledge_chunk_provenance_and_hashing() -> None:
    """Verify KnowledgeChunk retains provenance, semantic chunk type, and hashes."""
    chunk = KnowledgeChunk(
        id="chunk-001",
        document_id="doc-001",
        parent_problem_id="prob-101",
        subject="Toán",
        grade=10,
        problem_type="Phương trình bậc 2",
        chunk_type=ChunkType.METHOD,
        content="Phương pháp giải phương trình bậc hai bằng biệt thức Delta.",
        embedding_text="Toán 10 | Phương trình bậc 2 | Phương pháp giải phương trình bậc hai bằng biệt thức Delta.",
        content_hash="hash_123456",
        normalized_problem_hash="prob_hash_789",
        normalized_solution_hash="sol_hash_987",
        embedding_model="voyage-4",
        embedding_version="embed-v1",
    )
    assert chunk.chunk_type == ChunkType.METHOD
    assert chunk.embedding_model == "voyage-4"
    assert chunk.embedding_version == "embed-v1"
    assert chunk.quality_score == 1.0


def test_reference_knowledge_immutability_and_structure() -> None:
    """Verify ReferenceKnowledge contains methods, key steps, rubrics, and idempotency key."""
    key_step1 = KeyStep(
        step_id="step-1",
        step_index=1,
        description="Tính biệt thức Delta = b^2 - 4ac",
        mathematical_expression="\\Delta = (-5)^2 - 4(1)(6) = 1",
        expected_result="1",
        points=0.5,
    )
    key_step2 = KeyStep(
        step_id="step-2",
        step_index=2,
        description="Tính nghiệm x_1 = 3, x_2 = 2",
        mathematical_expression="x = \\frac{5 \\pm 1}{2}",
        expected_result="x=2; x=3",
        points=0.5,
    )
    method = SolutionMethod(
        method_id="m-01",
        method_name="Dùng biệt thức Delta",
        is_primary=True,
        key_steps=[key_step1, key_step2],
    )
    rubric = RubricItem(
        rubric_id="rub-1",
        key_step_id="step-1",
        criterion="Tính đúng Delta",
        max_score=0.5,
    )

    ref = ReferenceKnowledge(
        id="ref-q001-v1",
        idempotency_key="sha256_idempotent_key_abc",
        question_id="q-001",
        question_content_hash="q_hash_xyz",
        version=1,
        status=ReferenceStatus.COMPLETED,
        solution_methods=[method],
        rubrics=[rubric],
        expected_final_answers=["x=2", "x=3"],
    )

    assert ref.version == 1
    assert ref.idempotency_key == "sha256_idempotent_key_abc"
    assert len(ref.solution_methods) == 1
    assert len(ref.solution_methods[0].key_steps) == 2


def test_student_work_extraction_model() -> None:
    """Verify StudentWorkExtraction structure and extracted steps."""
    step = ExtractedStudentStep(
        step_index=1,
        raw_text="x^2 - 5x + 6 = 0",
        latex_content="x^2 - 5x + 6 = 0",
        confidence=0.98,
        page_number=1,
    )
    extraction = StudentWorkExtraction(
        submission_id="sub-100",
        question_id="q-001",
        overall_ocr_confidence=0.98,
        steps=[step],
    )
    assert extraction.overall_ocr_confidence == 0.98
    assert len(extraction.steps) == 1
    assert extraction.steps[0].raw_text == "x^2 - 5x + 6 = 0"


def test_student_grading_result_and_carry_over_error() -> None:
    """Verify StepEvaluation correctly flags first meaningful error and consequential errors."""
    step1 = StepEvaluation(
        step_index=1,
        matched_key_step_id="step-1",
        status=StepEvaluationStatus.CALCULATION_ERROR,
        is_first_meaningful_error=True,
        consequential_error=False,
        deduction=0.5,
        feedback="Tính sai biệt thức Delta = 5 thay vì 1.",
        verifier_type=VerifierType.DETERMINISTIC_ALGEBRA,
    )
    step2 = StepEvaluation(
        step_index=2,
        matched_key_step_id="step-2",
        status=StepEvaluationStatus.CONSEQUENTIAL_ERROR,
        is_first_meaningful_error=False,
        consequential_error=True,
        deduction=0.0,
        feedback="Công thức nghiệm áp dụng đúng từ Delta sai trước đó (lỗi dây chuyền, không trừ thêm điểm).",
        verifier_type=VerifierType.DETERMINISTIC_ALGEBRA,
    )

    result = EssayGradingResult(
        submission_id="sub-100",
        question_id="q-001",
        reference_id="ref-q001-v1",
        reference_version=1,
        detected_method_id="m-01",
        detected_method_name="Dùng biệt thức Delta",
        max_possible_score=1.0,
        suggested_score=0.5,
        step_evaluations=[step1, step2],
        review_status=ReviewRiskLevel.LOW_RISK_READY_FOR_QUICK_APPROVAL,
    )

    assert result.suggested_score == 0.5
    assert result.step_evaluations[0].is_first_meaningful_error is True
    assert result.step_evaluations[1].consequential_error is True
    assert result.step_evaluations[1].deduction == 0.0


def test_audit_trace_pii_masking() -> None:
    """Verify GradingAuditTrace stores replay metadata with masked student identifiers."""
    trace = GradingAuditTrace(
        replay_id="rep-999",
        submission_id="sub-100",
        question_id="q-001",
        reference_id="ref-q001-v1",
        reference_version=1,
        selected_context_snapshot_hash="snap_hash_123",
        masked_student_identifier="masked_std_***45",
    )
    assert trace.masked_student_identifier == "masked_std_***45"
    assert trace.replay_id == "rep-999"


def test_teacher_grading_feedback_model() -> None:
    """Verify teacher override feedback contract."""
    feedback = TeacherGradingFeedback(
        id="fb-001",
        submission_id="sub-100",
        question_id="q-001",
        reference_version=1,
        ai_suggested_score=0.5,
        teacher_final_score=0.75,
        score_delta=0.25,
        teacher_correction_reason="Châm chước phần công thức",
        changed_steps=[1],
        subject="Toán",
        grade=10,
    )
    assert feedback.score_delta == 0.25
    assert feedback.changed_steps == [1]


def test_ingest_official_rubric_accepts_frontend_camel_case_nested_methods() -> None:
    """Official rubric ingest accepts the payload shape emitted by the worker/frontend."""
    request = IngestOfficialRubricRequest.model_validate(
        {
            "questionId": "q-current",
            "rawProblem": "Tìm $x$",
            "isOfficial": True,
            "subject": "Toán",
            "grade": None,
            "rubric": {
                "rubricId": "rubric-1",
                "questionId": "q-stale",
                "coreConcept": "Điều kiện vuông góc",
                "finalAnswer": "$x=6$",
                "strategySteps": ["Đặt ẩn", "Giải phương trình"],
                "commonPitfalls": ["Sai dấu"],
                "methods": [
                    {
                        "methodId": "M01",
                        "methodName": "Cách giải chính",
                        "isPrimary": True,
                        "steps": [
                            {
                                "stepNumber": 1,
                                "description": "Đặt ẩn",
                                "solutionKey": "$C(x;0)$",
                                "criteria": "Đúng dạng tọa độ",
                            }
                        ],
                    }
                ],
            },
        }
    )

    assert request.question_id == "q-current"
    assert request.rubric.core_concept == "Điều kiện vuông góc"
    assert request.rubric.final_answer == "$x=6$"
    assert request.rubric.checkpoints[0].step_order == 1
    assert request.rubric.checkpoints[0].expected_outcome == "$C(x;0)$"


def test_public_web_production_allowed_blocked_without_teacher_verification() -> None:
    """Verify that PUBLIC_WEB documents require BOTH verified_by_teacher=True AND TEACHER_VERIFIED."""
    # Case 1: unverified + unreviewed -> fail
    with pytest.raises(ValidationError):
        KnowledgeDocument(
            id="doc-bad-1",
            title="Unverified VietJack Doc",
            source_type=SourceType.PUBLIC_WEB,
            source_name="VietJack",
            allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
            verified_by_teacher=False,
            review_status=ReviewStatus.UNREVIEWED,
        )

    # Case 2: verified_by_teacher=True but review_status=UNREVIEWED -> fail
    with pytest.raises(ValidationError):
        KnowledgeDocument(
            id="doc-bad-2",
            title="Half-verified VietJack Doc",
            source_type=SourceType.PUBLIC_WEB,
            source_name="VietJack",
            allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
            verified_by_teacher=True,
            review_status=ReviewStatus.UNREVIEWED,
        )

    # Case 3: verified_by_teacher=False but review_status=TEACHER_VERIFIED -> fail
    with pytest.raises(ValidationError):
        KnowledgeDocument(
            id="doc-bad-3",
            title="Half-verified VietJack Doc 2",
            source_type=SourceType.PUBLIC_WEB,
            source_name="VietJack",
            allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
            verified_by_teacher=False,
            review_status=ReviewStatus.TEACHER_VERIFIED,
        )

    # Case 4: BOTH verified_by_teacher=True AND review_status=TEACHER_VERIFIED -> pass
    valid_verified_doc = KnowledgeDocument(
        id="doc-ok",
        title="Verified VietJack Doc",
        source_type=SourceType.PUBLIC_WEB,
        source_name="VietJack",
        allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
        verified_by_teacher=True,
        review_status=ReviewStatus.TEACHER_VERIFIED,
    )
    assert valid_verified_doc.allowed_usage == AllowedUsage.PRODUCTION_ALLOWED


def test_chunk_governance_blocks_unreviewed_production_allowed() -> None:
    """Verify that KnowledgeChunk cannot be PRODUCTION_ALLOWED unless review_status=TEACHER_VERIFIED."""
    with pytest.raises(ValidationError):
        KnowledgeChunk(
            id="chunk-bad-unreviewed",
            document_id="doc-001",
            subject="Toán",
            grade=10,
            problem_type="Phương trình",
            chunk_type=ChunkType.METHOD,
            content="Phương pháp",
            embedding_text="Toán 10 | Phương pháp",
            content_hash="h1",
            allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
            review_status=ReviewStatus.UNREVIEWED,
        )

    # Valid when review_status=TEACHER_VERIFIED
    valid_chunk = KnowledgeChunk(
        id="chunk-good-verified",
        document_id="doc-001",
        subject="Toán",
        grade=10,
        problem_type="Phương trình",
        chunk_type=ChunkType.METHOD,
        content="Phương pháp",
        embedding_text="Toán 10 | Phương pháp",
        content_hash="h1",
        allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
        review_status=ReviewStatus.TEACHER_VERIFIED,
    )
    assert valid_chunk.review_status == ReviewStatus.TEACHER_VERIFIED


def test_suggested_score_cannot_exceed_max_possible_score() -> None:
    """Verify that EssayGradingResult raises ValidationError when suggested_score > max_possible_score."""
    with pytest.raises(ValidationError):
        EssayGradingResult(
            submission_id="sub-100",
            question_id="q-001",
            reference_id="ref-q001-v1",
            reference_version=1,
            max_possible_score=1.0,
            suggested_score=1.5,  # Exceeds max score!
        )


def test_embedding_vector_dto_encapsulation_and_dimension_check() -> None:
    """Verify that EmbeddingVector DTO enforces len(values) == dimension and positive dimension."""
    from app.services.essay_grading_stages import EmbeddingVector

    # Valid vector
    vec = EmbeddingVector(
        values=(0.1, 0.2, 0.3),
        model_name="voyage-4",
        model_version="embed-v1",
        dimension=3,
    )
    assert len(vec.values) == 3
    assert vec.dimension == 3

    # Mismatched dimension raises ValueError
    with pytest.raises(ValueError, match="does not match declared dimension"):
        EmbeddingVector(
            values=(0.1, 0.2),
            model_name="voyage-4",
            model_version="embed-v1",
            dimension=1024,
        )

    # Non-positive dimension raises ValueError
    with pytest.raises(ValueError, match="must be positive"):
        EmbeddingVector(
            values=(),
            model_name="voyage-4",
            model_version="embed-v1",
            dimension=0,
        )


def test_stage_protocol_classes_and_dtos() -> None:
    """Verify intermediate stage DTOs instantiation and protocol typing."""
    classification = QueryClassification(
        subject="Toán",
        grade=10,
        problem_type="Phương trình bậc 2",
        confidence=0.95,
        suggested_method_tags=["delta", "vi-et"],
    )
    assert classification.confidence == 0.95
    assert "delta" in classification.suggested_method_tags

    qg_result = QualityGateResult(
        is_passed=True,
        quality_score=1.0,
        violations=(),
    )
    assert qg_result.is_passed is True

    step_align = StepAlignment(
        student_step_index=1,
        matched_key_step_id="step-1",
        similarity_score=0.92,
    )
    assert step_align.similarity_score == 0.92

    method_match = MethodMatchResult(
        matched_method_id="m-01",
        matched_method_name="Dùng biệt thức Delta",
        confidence=0.96,
    )
    assert method_match.matched_method_id == "m-01"

    verification = VerificationOutcome(
        is_valid=True,
        confidence=1.0,
        evidence="SymPy simplify(lhs - rhs) == 0",
    )
    assert verification.is_valid is True

    # Check that protocols are recognized classes
    assert isinstance(QueryClassifierProtocol, type)
    assert isinstance(KnowledgeQualityGateProtocol, type)
    assert isinstance(KnowledgeIngestionProtocol, type)
    assert isinstance(HybridDiversityRetrieverProtocol, type)
    assert isinstance(ContextBudgetBuilderProtocol, type)
    assert isinstance(LLMReferenceResolverProtocol, type)
    assert isinstance(StudentWorkExtractorProtocol, type)
    assert isinstance(SolutionPathMatcherProtocol, type)
    assert isinstance(StepAlignerProtocol, type)
    assert isinstance(VerifierRouterProtocol, type)
    assert isinstance(LLMAdjudicatorProtocol, type)
    assert isinstance(DeterministicRubricScorerProtocol, type)
    assert isinstance(RiskEvaluatorProtocol, type)
