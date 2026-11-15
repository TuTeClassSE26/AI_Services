"""Retrieval row mapping does not need Postgres or Voyage."""

from app.schemas.chunk import ChunkPayload, SemanticCheckpoint
from app.services.assignment_generation.context_builder import select_generation_context
from app.services.essay_grading.retrieval_service import (
    RetrievalResultItem,
    RetrievalWeights,
    map_retrieval_rows,
)


def test_mapped_row_uses_record_id_and_keeps_checkpoints() -> None:
    rows = [
        _row(
            record_id="row-method-1",
            doc_id="TOAN_10_SGK_C02_B03_001",
            method_name="Delta",
            checkpoints=[
                SemanticCheckpoint(
                    step_order=1,
                    name="Tính delta",
                    expected_outcome="$\\Delta = b^2 - 4ac$",
                )
            ],
        )
    ]

    mapped = map_retrieval_rows(
        rows,
        query_text="Chương 2 phương trình",
        subject="Toán",
        query_vector=[0.1, 0.2],
        weights=RetrievalWeights(),
        top_k=5,
    )

    assert len(mapped) == 1
    assert mapped[0].chunk_id == "row-method-1"
    assert mapped[0].chunk_id != mapped[0].doc_id
    assert mapped[0].payload.checkpoints


def test_two_methods_of_one_problem_keep_distinct_ids() -> None:
    rows = [
        _row(record_id="row-delta", doc_id="DOC-1", method_name="Delta"),
        _row(record_id="row-factor", doc_id="DOC-1", method_name="Phân tích"),
    ]

    mapped = map_retrieval_rows(
        rows,
        query_text="phương trình",
        subject="Toán",
        query_vector=None,
        weights=RetrievalWeights(),
        top_k=5,
    )

    assert {item.chunk_id for item in mapped} == {"row-delta", "row-factor"}
    assert {item.doc_id for item in mapped} == {"DOC-1"}


def test_common_error_without_checkpoints_is_kept() -> None:
    mapped = map_retrieval_rows(
        [
            _row(
                record_id="row-error",
                doc_id="DOC-2",
                method_name=None,
                core_concept="",
                common_pitfalls=["sai dấu"],
            )
        ],
        query_text="sai dấu",
        subject="Toán",
        query_vector=None,
        weights=RetrievalWeights(),
        top_k=5,
    )

    assert len(mapped) == 1
    assert mapped[0].chunk_id == "row-error"
    assert mapped[0].payload.common_pitfalls == ["sai dấu"]


def test_empty_chunk_is_dropped() -> None:
    mapped = map_retrieval_rows(
        [
            _row(
                record_id="row-empty", doc_id="DOC-3", method_name=None, core_concept=""
            )
        ],
        query_text="toán",
        subject="Toán",
        query_vector=None,
        weights=RetrievalWeights(),
        top_k=5,
    )

    assert mapped == []


def test_generation_prompt_includes_sample_problem() -> None:
    item = RetrievalResultItem(
        chunk_id="row-1",
        doc_id="DOC-1",
        chunk_type="CHILD_METHOD",
        final_score=0.9,
        vector_score=0.8,
        lexical_score=0.2,
        metadata_score=1.0,
        raw_content="method text",
        payload=_payload(
            doc_id="DOC-1", method_name="Delta", raw_problem="SECRET PROBLEM"
        ),
    )

    context = select_generation_context([item])

    assert "SECRET PROBLEM" in context.prompt_text
    assert "Delta" in context.prompt_text
    assert context.source_problems == ["SECRET PROBLEM"]


def _row(
    *,
    record_id: str,
    doc_id: str,
    method_name: str | None = "Delta",
    core_concept: str = "Biệt thức",
    common_pitfalls: list[str] | None = None,
    checkpoints: list[SemanticCheckpoint] | None = None,
) -> dict[str, object]:
    payload = _payload(
        doc_id=doc_id,
        method_name=method_name,
        core_concept=core_concept,
        common_pitfalls=common_pitfalls or [],
        checkpoints=checkpoints or [],
    )
    return {
        "Id": record_id,
        "Content": payload.core_concept or method_name or "",
        "DocType": "CHILD_METHOD",
        "Subject": "Toán",
        "Grade": 10,
        "Metadata": payload.model_dump(),
        "vec_score": 0.5,
    }


def _payload(
    *,
    doc_id: str,
    method_name: str | None,
    core_concept: str = "Biệt thức",
    raw_problem: str = "Giải phương trình mẫu",
    common_pitfalls: list[str] | None = None,
    checkpoints: list[SemanticCheckpoint] | None = None,
) -> ChunkPayload:
    return ChunkPayload(
        doc_id=doc_id,
        chunk_type="CHILD_METHOD",
        subject="Toán",
        grade=10,
        topic="Chương 2: Bất phương trình",
        method_id="M01" if method_name else None,
        method_name=method_name,
        core_concept=core_concept,
        final_answer="x=1",
        raw_problem=raw_problem,
        checkpoints=checkpoints or [],
        common_pitfalls=common_pitfalls or [],
    )
