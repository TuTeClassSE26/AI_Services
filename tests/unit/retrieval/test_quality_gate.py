"""Unit tests for Knowledge Quality Gate Rule Engine."""

import pytest
from app.retrieval.quality_gate import KnowledgeQualityGate
from app.schemas.essay_grading import (
    AllowedUsage,
    ChunkType,
    KnowledgeChunk,
    KnowledgeDocument,
    ReviewStatus,
    SourceType,
)


@pytest.fixture
def quality_gate() -> KnowledgeQualityGate:
    return KnowledgeQualityGate(latex_strict=True)


@pytest.fixture
def sample_document() -> KnowledgeDocument:
    return KnowledgeDocument(
        id="doc-sgk-10",
        title="SGK Toan 10 - Chuong 3",
        source_type=SourceType.MINISTRY_TEXTBOOK,
        source_name="NXB Giao Duc",
        source_quality_rank=1,
        license="CC-BY-SA",
        allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
        verified_by_teacher=True,
        review_status=ReviewStatus.TEACHER_VERIFIED,
    )


def test_quality_gate_passes_valid_document(
    quality_gate: KnowledgeQualityGate, sample_document: KnowledgeDocument
) -> None:
    """Verify Quality Gate accepts a compliant verified textbook document."""
    res = quality_gate.evaluate_document(sample_document)
    assert res.is_passed is True
    assert res.quality_score == 1.0
    assert len(res.violations) == 0


def test_quality_gate_fails_rejected_document(
    quality_gate: KnowledgeQualityGate, sample_document: KnowledgeDocument
) -> None:
    """Verify Quality Gate rejects document with REJECTED review status."""
    rejected_doc = sample_document.model_copy(
        update={
            "review_status": ReviewStatus.REJECTED,
            "allowed_usage": AllowedUsage.REJECTED,
        }
    )
    res = quality_gate.evaluate_document(rejected_doc)
    assert res.is_passed is False
    assert any("REJECTED" in v for v in res.violations)


def test_quality_gate_fails_production_allowed_with_unknown_license(
    quality_gate: KnowledgeQualityGate, sample_document: KnowledgeDocument
) -> None:
    """Verify Quality Gate rejects PRODUCTION_ALLOWED document if license is UNKNOWN."""
    unknown_license_doc = sample_document.model_copy(update={"license": "UNKNOWN"})
    res = quality_gate.evaluate_document(unknown_license_doc)
    assert res.is_passed is False
    assert any("license" in v.lower() for v in res.violations)


def test_quality_gate_passes_valid_method_chunk(
    quality_gate: KnowledgeQualityGate, sample_document: KnowledgeDocument
) -> None:
    """Verify Quality Gate passes a complete METHOD chunk."""
    chunk = KnowledgeChunk(
        id="chunk-m1",
        document_id=sample_document.id,
        subject="Toán",
        grade=10,
        problem_type="Phương trình bậc hai",
        method_name="Biệt thức Delta",
        chunk_type=ChunkType.METHOD,
        content="Phương pháp giải bằng $\\Delta = b^2 - 4ac$.",
        embedding_text="Toan 10 | Delta",
        content_hash="h1",
        allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
        review_status=ReviewStatus.TEACHER_VERIFIED,
    )
    meta = {
        "method_name": "Biệt thức Delta",
        "applicable_conditions": "ax^2 + bx + c = 0, a != 0",
        "steps": ["Tính delta", "Xét dấu delta", "Kết luận nghiệm"],
    }
    res = quality_gate.evaluate_chunk(chunk, sample_document, raw_metadata=meta)
    assert res.is_passed is True
    assert len(res.violations) == 0


def test_quality_gate_fails_method_chunk_missing_method_name(
    quality_gate: KnowledgeQualityGate, sample_document: KnowledgeDocument
) -> None:
    """Verify Quality Gate rejects METHOD chunk without method_name."""
    chunk = KnowledgeChunk(
        id="chunk-m2",
        document_id=sample_document.id,
        subject="Toán",
        grade=10,
        problem_type="Phương trình",
        method_name=None,
        chunk_type=ChunkType.METHOD,
        content="Phương pháp không tên.",
        embedding_text="Toan 10",
        content_hash="h2",
        allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
        review_status=ReviewStatus.TEACHER_VERIFIED,
    )
    res = quality_gate.evaluate_chunk(chunk, sample_document, raw_metadata={})
    assert res.is_passed is False
    assert any("method_name" in v for v in res.violations)


def test_quality_gate_fails_worked_example_missing_parent_problem_id(
    quality_gate: KnowledgeQualityGate, sample_document: KnowledgeDocument
) -> None:
    """Verify Quality Gate rejects WORKED_EXAMPLE chunk lacking parent_problem_id."""
    chunk = KnowledgeChunk(
        id="chunk-we1",
        document_id=sample_document.id,
        parent_problem_id=None,  # Missing!
        subject="Toán",
        grade=10,
        problem_type="Phương trình bậc hai",
        chunk_type=ChunkType.WORKED_EXAMPLE,
        content="Giải $x^2 - 5x + 6 = 0$. Đáp án: $x=2, x=3$.",
        embedding_text="Toan 10",
        content_hash="h3",
        allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
        review_status=ReviewStatus.TEACHER_VERIFIED,
    )
    meta = {"solution_steps": ["b1", "b2"], "final_answer": "x=2, x=3"}
    res = quality_gate.evaluate_chunk(chunk, sample_document, raw_metadata=meta)
    assert res.is_passed is False
    assert any("parent_problem_id" in v for v in res.violations)


def test_quality_gate_fails_truncated_solution(
    quality_gate: KnowledgeQualityGate, sample_document: KnowledgeDocument
) -> None:
    """Verify Quality Gate detects solutions cut in the middle."""
    chunk = KnowledgeChunk(
        id="chunk-we2",
        document_id=sample_document.id,
        parent_problem_id="prob-1",
        subject="Toán",
        grade=10,
        problem_type="Phương trình bậc hai",
        chunk_type=ChunkType.WORKED_EXAMPLE,
        content="Giải $x^2 - 5x + 6 = 0$. Ta có $\\Delta = 1$, suy ra...",
        embedding_text="Toan 10",
        content_hash="h4",
        allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
        review_status=ReviewStatus.TEACHER_VERIFIED,
    )
    meta = {"is_truncated": True}
    res = quality_gate.evaluate_chunk(chunk, sample_document, raw_metadata=meta)
    assert res.is_passed is False
    assert any("truncated" in v for v in res.violations)


def test_quality_gate_fails_method_chunk_missing_conditions_or_steps(
    quality_gate: KnowledgeQualityGate, sample_document: KnowledgeDocument
) -> None:
    """Verify Quality Gate rejects METHOD chunk missing applicable_conditions or steps."""
    chunk = KnowledgeChunk(
        id="chunk-m3",
        document_id=sample_document.id,
        subject="Toán",
        grade=10,
        problem_type="Phương trình",
        method_name="Delta",
        chunk_type=ChunkType.METHOD,
        content="Phương pháp",
        embedding_text="Toan 10",
        content_hash="h3",
        allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
        review_status=ReviewStatus.TEACHER_VERIFIED,
    )
    # Missing applicable_conditions
    res1 = quality_gate.evaluate_chunk(
        chunk, sample_document, raw_metadata={"method_name": "Delta", "steps": ["b1"]}
    )
    assert res1.is_passed is False
    assert any("applicable_conditions" in v for v in res1.violations)

    # Missing steps
    res2 = quality_gate.evaluate_chunk(
        chunk,
        sample_document,
        raw_metadata={"method_name": "Delta", "applicable_conditions": "a!=0"},
    )
    assert res2.is_passed is False
    assert any("steps" in v for v in res2.violations)


def test_quality_gate_fails_worked_example_missing_statement_steps_or_final_answer(
    quality_gate: KnowledgeQualityGate, sample_document: KnowledgeDocument
) -> None:
    """Verify Quality Gate rejects WORKED_EXAMPLE chunk missing problem_statement, solution_steps, or final_answer."""
    chunk = KnowledgeChunk(
        id="chunk-we3",
        document_id=sample_document.id,
        parent_problem_id="prob-1",
        subject="Toán",
        grade=10,
        problem_type="Phương trình",
        chunk_type=ChunkType.WORKED_EXAMPLE,
        content="Nội dung giải",
        embedding_text="Toan 10",
        content_hash="h4",
        allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
        review_status=ReviewStatus.TEACHER_VERIFIED,
    )

    # Missing problem_statement
    res1 = quality_gate.evaluate_chunk(
        chunk,
        sample_document,
        raw_metadata={"solution_steps": ["b1"], "final_answer": "x=1"},
    )
    assert res1.is_passed is False
    assert any("problem_statement" in v for v in res1.violations)

    # Missing solution_steps
    res2 = quality_gate.evaluate_chunk(
        chunk,
        sample_document,
        raw_metadata={"problem_statement": "Đề bài", "final_answer": "x=1"},
    )
    assert res2.is_passed is False
    assert any("solution_steps" in v for v in res2.violations)

    # Missing final_answer
    res3 = quality_gate.evaluate_chunk(
        chunk,
        sample_document,
        raw_metadata={"problem_statement": "Đề bài", "solution_steps": ["b1"]},
    )
    assert res3.is_passed is False
    assert any("final_answer" in v for v in res3.violations)


def test_quality_gate_fails_common_error_missing_bad_step_or_deduction(
    quality_gate: KnowledgeQualityGate, sample_document: KnowledgeDocument
) -> None:
    """Verify Quality Gate rejects COMMON_ERROR chunk missing bad_step_example or deduction_rule."""
    chunk = KnowledgeChunk(
        id="chunk-err-1",
        document_id=sample_document.id,
        subject="Toán",
        grade=10,
        problem_type="Phương trình",
        chunk_type=ChunkType.COMMON_ERROR,
        content="Quên xét điều kiện",
        embedding_text="Toan 10 | Error",
        content_hash="herr",
        allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
        review_status=ReviewStatus.TEACHER_VERIFIED,
    )

    # Missing bad_step_example
    res1 = quality_gate.evaluate_chunk(
        chunk,
        sample_document,
        raw_metadata={"error_code": "ERR_NO_COND", "deduction_rule": "-0.5"},
    )
    assert res1.is_passed is False
    assert any("bad_step_example" in v for v in res1.violations)

    # Missing deduction_rule
    res2 = quality_gate.evaluate_chunk(
        chunk,
        sample_document,
        raw_metadata={"error_code": "ERR_NO_COND", "bad_step_example": "x = 1"},
    )
    assert res2.is_passed is False
    assert any("deduction_rule" in v for v in res2.violations)


def test_quality_gate_fails_malformed_latex_environments_and_unbalanced_braces(
    quality_gate: KnowledgeQualityGate, sample_document: KnowledgeDocument
) -> None:
    """Verify Quality Gate rejects mismatched LaTeX environments and unbalanced curly braces."""
    # 1. Unclosed braces inside $...$
    chunk1 = KnowledgeChunk(
        id="chunk-latex-brace",
        document_id=sample_document.id,
        parent_problem_id="p1",
        subject="Toán",
        grade=10,
        problem_type="Phương trình",
        chunk_type=ChunkType.WORKED_EXAMPLE,
        content=r"Giải phương trình $\frac{x+1}{x-1} = \sqrt{x^{2}$ và tìm nghiệm.",
        embedding_text="Toan 10",
        content_hash="h-latex-1",
        allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
        review_status=ReviewStatus.TEACHER_VERIFIED,
    )
    res1 = quality_gate.evaluate_chunk(
        chunk1,
        sample_document,
        raw_metadata={
            "problem_statement": "Giải",
            "solution_steps": ["b1"],
            "final_answer": "x=1",
        },
    )
    assert res1.is_passed is False
    assert any("unbalanced curly braces" in v for v in res1.violations)

    # 2. Mismatched environment closure \begin{matrix} ... \end{cases}
    chunk2 = KnowledgeChunk(
        id="chunk-latex-env",
        document_id=sample_document.id,
        parent_problem_id="p1",
        subject="Toán",
        grade=10,
        problem_type="Phương trình",
        chunk_type=ChunkType.WORKED_EXAMPLE,
        content=r"Xét hệ phương trình \begin{matrix} x+y=1 \\ x-y=2 \end{cases}",
        embedding_text="Toan 10",
        content_hash="h-latex-2",
        allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
        review_status=ReviewStatus.TEACHER_VERIFIED,
    )
    res2 = quality_gate.evaluate_chunk(
        chunk2,
        sample_document,
        raw_metadata={
            "problem_statement": "Xét",
            "solution_steps": ["b1"],
            "final_answer": "x=1",
        },
    )
    assert res2.is_passed is False
    assert any(
        "Mismatched LaTeX environment closure" in v or "environment mismatch" in v
        for v in res2.violations
    )
