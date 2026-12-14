"""Teacher-confirmed (official) rubrics feed the RAG knowledge base used for later rubric generation."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from app.schemas.chunk import ChunkPayload, SemanticCheckpoint
from app.schemas.essay_grading_http import IngestOfficialRubricRequest
from app.services.essay_grading.chunking_service import ChunkingService
from app.services.essay_grading.http_use_cases import ingest_official_rubric
from app.services.essay_grading.retrieval_service import RetrievalResultItem
from app.services.essay_grading.rubric_generator import RubricGeneratorService


def _request(**overrides) -> IngestOfficialRubricRequest:
    payload = {
        "questionId": "q-official",
        "rawProblem": "Giải phương trình $x^2 - 7x + 6 = 0$.",
        "isOfficial": True,
        "subject": "Toán",
        "grade": 9,
        "topic": "Toán",
        "rubric": {
            "coreConcept": "Phương trình bậc hai",
            "finalAnswer": "$x = 1$ hoặc $x = 6$",
            "commonPitfalls": ["Quên loại nghiệm âm", "  "],
            "gradingNotes": ["Dữ liệu cũ: phải được bỏ qua"],
            "steps": [
                {
                    "stepNumber": 1,
                    "description": "Tính biệt thức",
                    "solutionKey": r"$\Delta = 25$",
                    "maxScore": 0.5,
                },
                {
                    "stepNumber": 2,
                    "description": "Kết luận nghiệm",
                    "solutionKey": "$x = 1$; $x = 6$",
                    "maxScore": 0.5,
                },
            ],
        },
    }
    payload.update(overrides)
    return IngestOfficialRubricRequest.model_validate(payload)


async def _ingest(request: IngestOfficialRubricRequest):
    retrieval = MagicMock()
    retrieval.retrieve_reference_rubrics = AsyncMock(return_value=[])
    kb = MagicMock()
    kb.ingest_official_rubric = AsyncMock(return_value=3)
    response = await ingest_official_rubric(request, retrieval, kb)
    return response, kb.ingest_official_rubric.await_args.args[0]


@pytest.mark.asyncio
async def test_ingest_keeps_grade_and_pitfalls_of_the_official_rubric():
    response, doc = await _ingest(_request())

    assert response.status == "success"
    assert doc.metadata.grade == 9
    assert doc.metadata.source_provider == "TeacherOfficial"
    assert [p for p in doc.distilled_rubric.common_pitfalls if p.strip()] == [
        "Quên loại nghiệm âm"
    ]
    assert "grading_notes" not in doc.distilled_rubric.methods[0].model_dump()


@pytest.mark.asyncio
async def test_ingest_does_not_index_the_subject_name_as_topic():
    _, doc = await _ingest(_request())
    assert doc.metadata.topic.casefold() != "toán"


@pytest.mark.asyncio
async def test_ingest_keeps_a_real_topic():
    _, doc = await _ingest(_request(topic="Phương trình bậc hai một ẩn"))
    assert doc.metadata.topic == "Phương trình bậc hai một ẩn"


@pytest.mark.asyncio
async def test_chunks_of_the_official_rubric_carry_pitfalls():
    _, doc = await _ingest(_request())
    chunks = ChunkingService().chunk_rubric_document(doc)
    assert chunks
    assert all("Quên loại nghiệm âm" in c.payload.common_pitfalls for c in chunks)


@pytest.mark.asyncio
async def test_near_identical_official_rubric_is_reused_with_its_pitfalls():
    payload = ChunkPayload(
        doc_id="q-official",
        chunk_type="PARENT_DOC",
        subject="Toán",
        grade=9,
        topic="Phương trình bậc hai",
        raw_problem="Giải phương trình $x^2 - 7x + 6 = 0$.",
        core_concept="Phương trình bậc hai",
        final_answer="$x = 1$ hoặc $x = 6$",
        checkpoints=[
            SemanticCheckpoint(
                step_order=1,
                name="Kết luận nghiệm",
                expected_outcome="$x = 1$; $x = 6$",
            )
        ],
        common_pitfalls=["Quên loại nghiệm âm"],
    )
    match = RetrievalResultItem(
        chunk_id="q-official_PARENT",
        doc_id="q-official",
        chunk_type="PARENT_DOC",
        final_score=0.97,
        vector_score=0.97,
        lexical_score=0.97,
        metadata_score=1.0,
        payload=payload,
        raw_content=payload.raw_problem,
    )
    retrieval = MagicMock()
    retrieval.retrieve_reference_rubrics = AsyncMock(return_value=[match])
    llm = MagicMock()
    llm.create_structured_completion = AsyncMock()

    result = await RubricGeneratorService(retrieval, llm).generate_rubric_for_question(
        raw_problem=payload.raw_problem, subject="Toán", grade=9
    )

    llm.create_structured_completion.assert_not_awaited()
    assert result.common_pitfalls == ["Quên loại nghiệm âm"]
