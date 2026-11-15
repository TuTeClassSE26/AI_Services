"""Unit tests for Knowledge Ingestion Service and Embedding Repository."""

import pytest
from app.core.config import Settings
from app.retrieval.embedding_repository import EmbeddingRepository
from app.retrieval.knowledge_ingest_service import KnowledgeIngestService
from app.retrieval.quality_gate import KnowledgeQualityGate
from app.schemas.essay_grading import (
    AllowedUsage,
    ChunkType,
    KnowledgeChunk,
    KnowledgeDocument,
    ReviewStatus,
    SourceType,
)
from app.services.essay_grading_stages import EmbeddingVector


@pytest.fixture
def settings() -> Settings:
    return Settings(
        embedding_model="voyage-4",
        embedding_version="embed-v1",
        embedding_dimension=1024,
        allow_mock_embedding=True,
    )


@pytest.fixture
def repo(settings: Settings) -> EmbeddingRepository:
    return EmbeddingRepository(
        target_model=settings.embedding_model,
        target_version=settings.embedding_version,
        dimension=settings.embedding_dimension,
    )


@pytest.fixture
def quality_gate() -> KnowledgeQualityGate:
    return KnowledgeQualityGate(latex_strict=True)


@pytest.fixture
def ingest_service(
    settings: Settings,
    quality_gate: KnowledgeQualityGate,
    repo: EmbeddingRepository,
) -> KnowledgeIngestService:
    return KnowledgeIngestService(
        settings=settings,
        quality_gate=quality_gate,
        embedding_repo=repo,
    )


@pytest.fixture
def textbook_doc() -> KnowledgeDocument:
    return KnowledgeDocument(
        id="doc-math10-alg",
        title="Đại số 10 - Phương trình",
        source_type=SourceType.INTERNAL_VERIFIED,
        source_name="TuteClass Curated",
        source_quality_rank=1,
        license="Internal",
        allowed_usage=AllowedUsage.PRODUCTION_ALLOWED,
        verified_by_teacher=True,
        review_status=ReviewStatus.TEACHER_VERIFIED,
    )


@pytest.mark.asyncio
async def test_embedding_repository_guardrails(repo: EmbeddingRepository) -> None:
    """Verify EmbeddingRepository prevents vector dimension or version mixing."""
    chunk = KnowledgeChunk(
        id="c1",
        document_id="d1",
        subject="Toán",
        grade=10,
        problem_type="Phương trình",
        chunk_type=ChunkType.METHOD,
        content="Content",
        embedding_text="Embedding text",
        content_hash="h1",
    )

    # 1. Version mismatch
    with pytest.raises(ValueError, match="Embedding version mismatch"):
        vec_wrong_ver = EmbeddingVector(
            values=tuple(0.1 for _ in range(1024)),
            model_name="voyage-4",
            model_version="embed-v2",  # Target is embed-v1
            dimension=1024,
        )
        await repo.save_chunk(chunk, vec_wrong_ver)

    # 2. Model mismatch
    with pytest.raises(ValueError, match="Embedding model mismatch"):
        vec_wrong_model = EmbeddingVector(
            values=tuple(0.1 for _ in range(1024)),
            model_name="openai-text-3",  # Target is voyage-4
            model_version="embed-v1",
            dimension=1024,
        )
        await repo.save_chunk(chunk, vec_wrong_model)

    # 3. Dimension mismatch in EmbeddingVector creation
    with pytest.raises(ValueError, match="does not match declared dimension"):
        EmbeddingVector(
            values=(0.1, 0.2),  # 2 != 1024
            model_name="voyage-4",
            model_version="embed-v1",
            dimension=1024,
        )


@pytest.mark.asyncio
async def test_ingest_service_normalizes_and_indexes_valid_items(
    ingest_service: KnowledgeIngestService,
    textbook_doc: KnowledgeDocument,
    repo: EmbeddingRepository,
) -> None:
    """Verify ingestion pipeline normalizes, generates dual hashes, and saves chunks."""
    raw_items = [
        {
            "id": "chunk-quad-01",
            "parent_problem_id": "prob-quad-01",
            "subject": "Toán",
            "grade": 10,
            "topic": "Phương trình bậc hai",
            "problem_type": "Giải phương trình",
            "method_name": "Biệt thức Delta",
            "chunk_type": "WORKED_EXAMPLE",
            "problem_statement": "Giải phương trình $x^2 - 5x + 6 = 0$.",
            "solution": "Ta có $\\Delta = (-5)^2 - 4(1)(6) = 1 > 0$. Phương trình có hai nghiệm $x=2, x=3$.",
            "solution_steps": ["Tính Delta = 1", "Tính nghiệm x1=2, x2=3"],
            "final_answer": "x = 2; x = 3",
        },
        {
            "id": "chunk-quad-02",
            "subject": "Toán",
            "grade": 10,
            "topic": "Phương trình bậc hai",
            "problem_type": "Giải phương trình",
            "method_name": "Biệt thức Delta",
            "chunk_type": "METHOD",
            "content": "Phương pháp giải bằng $\\Delta$: $ax^2 + bx + c = 0$.",
            "applicable_conditions": "a != 0",
            "steps": ["Tính delta", "Xét dấu delta"],
        },
    ]

    indexed_chunks = await ingest_service.ingest_document(textbook_doc, raw_items)

    assert len(indexed_chunks) == 2
    assert repo.count() == 2

    # Verify hashes and embedding_text generated
    we_chunk = indexed_chunks[0]
    assert we_chunk.normalized_problem_hash is not None
    assert we_chunk.normalized_solution_hash is not None
    assert "Môn Toán lớp 10" in we_chunk.embedding_text
    assert "Biệt thức Delta" in we_chunk.embedding_text

    stored_rec = await repo.get_chunk("chunk-quad-01")
    assert stored_rec is not None
    assert stored_rec.vector.dimension == 1024


@pytest.mark.asyncio
async def test_ingest_service_deduplicates_identical_solution(
    ingest_service: KnowledgeIngestService,
    textbook_doc: KnowledgeDocument,
    repo: EmbeddingRepository,
) -> None:
    """Verify ingest service skips indexing duplicate items with matching composite problem/solution."""
    item = {
        "id": "item-orig",
        "parent_problem_id": "p1",
        "subject": "Toán",
        "grade": 10,
        "problem_type": "Phương trình",
        "chunk_type": "WORKED_EXAMPLE",
        "problem_statement": "Giải $x^2 - 1 = 0$.",
        "solution": "$x = 1$ hoặc $x = -1$.",
        "solution_steps": ["x=1, x=-1"],
        "final_answer": "x = \\pm 1",
    }
    duplicate_item = {
        "id": "item-dupe",
        "parent_problem_id": "p2",
        "subject": "Toán",
        "grade": 10,
        "problem_type": "Phương trình",
        "chunk_type": "WORKED_EXAMPLE",
        "problem_statement": "Giải $x^2 - 1 = 0$.",
        "solution": "$x = 1$ hoặc $x = -1$.",  # Identical normalized problem & solution!
        "solution_steps": ["x=1, x=-1"],
        "final_answer": "x = \\pm 1",
    }

    res = await ingest_service.ingest_document(textbook_doc, [item, duplicate_item])

    # Second item must be skipped due to composite duplicate
    assert len(res) == 1
    assert repo.count() == 1
    assert res[0].id == "item-orig"


@pytest.mark.asyncio
async def test_ingest_service_handles_same_problem_different_methods(
    ingest_service: KnowledgeIngestService,
    textbook_doc: KnowledgeDocument,
    repo: EmbeddingRepository,
) -> None:
    """Verify same problem with different solving methods links canonical parent_problem_id."""
    method_delta = {
        "id": "item-p1-delta",
        "parent_problem_id": "prob-canonical-01",
        "subject": "Toán",
        "grade": 10,
        "problem_type": "Phương trình bậc hai",
        "method_name": "Delta",
        "chunk_type": "WORKED_EXAMPLE",
        "problem_statement": "Giải phương trình $x^2 - 5x + 6 = 0$.",
        "solution": "Dùng Delta = 1. Nghiệm x=2, x=3.",
        "solution_steps": ["Delta = 1", "x1=2, x2=3"],
        "final_answer": "x = 2; x = 3",
    }
    method_factor = {
        "id": "item-p1-factor",
        "parent_problem_id": "temp-prob-id",  # Different temporary id
        "subject": "Toán",
        "grade": 10,
        "problem_type": "Phương trình bậc hai",
        "method_name": "Phân tích nhân tử",
        "chunk_type": "WORKED_EXAMPLE",
        "problem_statement": "Giải phương trình $x^2 - 5x + 6 = 0$.",  # Same normalized problem!
        "solution": "Biến đổi (x-2)(x-3) = 0. Nghiệm x=2, x=3.",  # Different solution!
        "solution_steps": ["(x-2)(x-3) = 0", "x=2, x=3"],
        "final_answer": "x = 2; x = 3",
    }

    res = await ingest_service.ingest_document(
        textbook_doc, [method_delta, method_factor]
    )

    # Both chunks indexed, and second chunk inherits canonical parent_problem_id
    assert len(res) == 2
    assert repo.count() == 2
    assert res[0].parent_problem_id == "prob-canonical-01"
    assert res[1].parent_problem_id == "prob-canonical-01"


@pytest.mark.asyncio
async def test_ingest_service_parses_raw_text_json_or_sections(
    ingest_service: KnowledgeIngestService,
    textbook_doc: KnowledgeDocument,
) -> None:
    """Verify ingest service parses raw JSON text string properly."""
    raw_json_str = """
    [
      {
        "id": "raw-chunk-1",
        "parent_problem_id": "p-raw-1",
        "subject": "Toán",
        "grade": 10,
        "problem_type": "Phương trình",
        "chunk_type": "WORKED_EXAMPLE",
        "problem_statement": "Giải $2x = 4$.",
        "solution": "$x = 2$.",
        "solution_steps": ["x = 4 / 2 = 2"],
        "final_answer": "x = 2"
      }
    ]
    """
    chunks = await ingest_service.ingest_document(textbook_doc, raw_json_str)
    assert len(chunks) == 1
    assert chunks[0].id == "raw-chunk-1"


@pytest.mark.asyncio
async def test_ingest_service_parses_raw_markdown_sections(
    ingest_service: KnowledgeIngestService,
    textbook_doc: KnowledgeDocument,
) -> None:
    """Verify semantic section parser handles markdown text with method and worked examples."""
    markdown_doc = """
    ## Phương pháp: Biệt thức Delta
    Điều kiện: a != 0
    1. Tính Delta = b^2 - 4ac
    2. Xét dấu Delta để tìm nghiệm

    ---

    ## Bài toán: Giải phương trình bậc hai
    Đề bài: Giải phương trình $x^2 - 3x + 2 = 0$.
    1. Tính Delta = (-3)^2 - 4*1*2 = 1.
    2. Nghiệm x1 = 1, x2 = 2.
    Đáp án: x = 1 hoặc x = 2.
    """
    chunks = await ingest_service.ingest_document(textbook_doc, markdown_doc)
    assert len(chunks) == 2
    assert chunks[0].chunk_type == ChunkType.METHOD
    assert chunks[0].method_name == "Biệt thức Delta"
    assert chunks[1].chunk_type == ChunkType.WORKED_EXAMPLE
    assert "x^2 - 3x + 2 = 0" in chunks[1].content


@pytest.mark.asyncio
async def test_ingest_with_report_tracks_accepted_rejected_and_duplicates(
    ingest_service: KnowledgeIngestService,
    textbook_doc: KnowledgeDocument,
) -> None:
    """Verify ingest_with_report returns complete audit statistics and violation breakdown."""
    items = [
        # 1. Valid method chunk
        {
            "id": "valid_m1",
            "chunk_type": ChunkType.METHOD.value,
            "method_name": "Phân tích nhân tử",
            "applicable_conditions": "Đa thức có nghiệm hữu tỉ",
            "steps": ["Tìm nghiệm", "Phân tích"],
            "content": "Phân tích nhân tử",
        },
        # 2. Invalid chunk (METHOD missing steps) -> rejected
        {
            "id": "invalid_m2",
            "chunk_type": ChunkType.METHOD.value,
            "method_name": "Phương pháp thiếu bước",
            "applicable_conditions": "None",
            "steps": [],
            "content": "Phương pháp sai",
        },
        # 3. Valid worked example 1
        {
            "id": "valid_we1",
            "parent_problem_id": "prob-001",
            "problem_type": "Phương trình",
            "chunk_type": ChunkType.WORKED_EXAMPLE.value,
            "problem_statement": "Giải $x^2 - 4 = 0$",
            "solution_steps": ["x = 2", "x = -2"],
            "final_answer": "x = \\pm 2",
            "content": "Giải x^2 - 4 = 0",
        },
        # 4. Duplicate worked example with exact same problem and solution content
        {
            "id": "dup_we2",
            "parent_problem_id": "prob-002",
            "problem_type": "Phương trình",
            "chunk_type": ChunkType.WORKED_EXAMPLE.value,
            "problem_statement": "Giải $x^2 - 4 = 0$",
            "solution": "Giải x^2 - 4 = 0",  # Same problem and solution content
            "solution_steps": ["x = 2", "x = -2"],
            "final_answer": "x = \\pm 2",
            "content": "Giải x^2 - 4 = 0",
        },
    ]

    report = await ingest_service.ingest_with_report(textbook_doc, items)

    assert report.document_id == textbook_doc.id
    assert report.total_parsed == 4
    assert len(report.accepted_chunks) == 2
    assert report.total_indexed == 2

    # Verify rejected item record
    assert len(report.rejected_items) == 1
    assert report.rejected_items[0].item_id == "invalid_m2"
    assert any("steps" in v for v in report.rejected_items[0].violations)

    # Verify duplicate item record
    assert len(report.duplicate_items) == 1
    assert report.duplicate_items[0].item_id == "dup_we2"
    assert report.duplicate_items[0].reason == "DUPLICATE_COMPOSITE_KEY"
    assert report.execution_time_ms > 0


@pytest.mark.asyncio
async def test_ingest_service_rejects_markdown_with_missing_mandatory_fields(
    ingest_service: KnowledgeIngestService,
    textbook_doc: KnowledgeDocument,
) -> None:
    """Verify markdown sections missing required fields are rejected by QualityGate without fake defaults."""
    incomplete_markdown = """
    ## Phương pháp: Phương pháp không có điều kiện và bước giải

    ---

    ## Bài toán: Giải phương trình thiếu đáp án
    Đề bài: Giải phương trình x^2 - 1 = 0
    """
    report = await ingest_service.ingest_with_report(textbook_doc, incomplete_markdown)

    assert report.total_parsed == 2
    assert len(report.accepted_chunks) == 0
    assert len(report.rejected_items) == 2
    assert any(
        "applicable_conditions" in v for v in report.rejected_items[0].violations
    )
    assert any(
        "solution_steps" in v or "final_answer" in v
        for v in report.rejected_items[1].violations
    )


@pytest.mark.asyncio
async def test_repo_find_existing_hashes_batch_lookup(
    repo: EmbeddingRepository,
    textbook_doc: KnowledgeDocument,
    settings: Settings,
) -> None:
    """Verify O(1) bulk hash lookup method in repository."""
    chunk1 = KnowledgeChunk(
        id="c1",
        document_id=textbook_doc.id,
        parent_problem_id="p1",
        subject="Toán",
        grade=10,
        problem_type="Phương trình",
        chunk_type=ChunkType.WORKED_EXAMPLE,
        content="Nội dung 1",
        embedding_text="Embedding text 1",
        content_hash="ch1",
        normalized_problem_hash="ph1",
        normalized_solution_hash="sh1",
    )
    vec1 = EmbeddingVector(
        values=tuple(0.1 for _ in range(settings.embedding_dimension)),
        model_name=settings.embedding_model,
        model_version=settings.embedding_version,
        dimension=settings.embedding_dimension,
    )
    await repo.save_chunk(chunk1, vec1)

    found_probs, found_sols = await repo.find_existing_hashes(
        ["ph1", "ph2"], ["sh1", "sh2"]
    )
    assert "ph1" in found_probs
    assert found_probs["ph1"].chunk.id == "c1"
    assert "ph2" not in found_probs

    assert "sh1" in found_sols
    assert found_sols["sh1"].chunk.id == "c1"
    assert "sh2" not in found_sols
