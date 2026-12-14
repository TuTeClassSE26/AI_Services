"""Teacher-confirmed rubrics in RAG are private to the teacher who confirmed them."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from app.core.config import Settings
from app.schemas.essay_grading import BatchRubricGenerationRequested
from app.schemas.essay_grading_http import (
    BatchGenerateRubricsRequest,
    GenerateRubricRequest,
    IngestOfficialRubricRequest,
)
from app.services.essay_grading.chunking_service import ChunkingService
from app.services.essay_grading.http_use_cases import (
    generate_rubric,
    generate_rubrics_batch,
    ingest_official_rubric,
)
from app.services.essay_grading.retrieval_service import HybridRetrievalService
from app.services.essay_grading.rubric_generator import (
    LLMRubricCheckpointDraft,
    LLMRubricDraftOutput,
    RubricGeneratorService,
)

TEACHER = "11111111-1111-1111-1111-111111111111"


def _ingest_request(**overrides) -> IngestOfficialRubricRequest:
    payload = {
        "questionId": "q-owned",
        "rawProblem": "Giải phương trình $x^2 - 7x + 6 = 0$.",
        "isOfficial": True,
        "subject": "Toán",
        "grade": 9,
        "topic": "Phương trình bậc hai",
        "ownerTeacherId": TEACHER,
        "rubric": {
            "coreConcept": "Phương trình bậc hai",
            "finalAnswer": "$x = 1$ hoặc $x = 6$",
            "steps": [
                {
                    "stepNumber": 1,
                    "description": "Kết luận",
                    "solutionKey": "$x=1$; $x=6$",
                    "maxScore": 1,
                }
            ],
        },
    }
    payload.update(overrides)
    payload = {k: v for k, v in payload.items() if v is not None}
    return IngestOfficialRubricRequest.model_validate(payload)


@pytest.mark.asyncio
async def test_ingest_tags_chunks_with_owner_and_scopes_its_own_lookup():
    retrieval = MagicMock()
    retrieval.retrieve_reference_rubrics = AsyncMock(return_value=[])
    kb = MagicMock()
    kb.ingest_official_rubric = AsyncMock(return_value=2)

    await ingest_official_rubric(_ingest_request(), retrieval, kb)

    doc = kb.ingest_official_rubric.await_args.args[0]
    assert doc.metadata.owner_teacher_id == TEACHER
    assert (
        retrieval.retrieve_reference_rubrics.await_args.kwargs["owner_teacher_id"]
        == TEACHER
    )
    chunks = ChunkingService().chunk_rubric_document(doc)
    assert chunks
    assert all(c.payload.owner_teacher_id == TEACHER for c in chunks)
    assert all(c.payload.model_dump()["ownerTeacherId"] == TEACHER for c in chunks)


@pytest.mark.parametrize(
    "key", ["owner_teacher_id", "ownerTeacherId", "teacher_id", "teacherId"]
)
def test_requests_accept_owner_aliases(key):
    assert (
        _ingest_request(**{"ownerTeacherId": None, key: TEACHER}).owner_teacher_id
        == TEACHER
    )
    gen = GenerateRubricRequest.model_validate({"rawProblem": "Đề", key: TEACHER})
    assert gen.owner_teacher_id == TEACHER


def _generator() -> tuple[RubricGeneratorService, MagicMock]:
    retrieval = MagicMock()
    retrieval.retrieve_reference_rubrics = AsyncMock(return_value=[])
    llm = MagicMock()
    llm.create_structured_completion = AsyncMock(
        return_value=LLMRubricDraftOutput(
            core_concept="c",
            final_answer="$x=1$",
            checkpoints=[
                LLMRubricCheckpointDraft(
                    step_order=1, name="Kết quả", expected_outcome="$x=1$"
                )
            ],
        )
    )
    return RubricGeneratorService(retrieval, llm), retrieval


@pytest.mark.asyncio
async def test_single_generation_retrieves_within_teacher_scope():
    generator, retrieval = _generator()
    await generate_rubric(
        GenerateRubricRequest.model_validate(
            {"rawProblem": "Đề", "teacherId": TEACHER}
        ),
        generator,
    )
    assert (
        retrieval.retrieve_reference_rubrics.await_args.kwargs["owner_teacher_id"]
        == TEACHER
    )


@pytest.mark.asyncio
async def test_batch_generation_falls_back_to_request_level_owner():
    generator, retrieval = _generator()
    request = BatchGenerateRubricsRequest.model_validate(
        {
            "teacherId": TEACHER,
            "questions": [{"rawProblem": "Đề 1"}, {"rawProblem": "Đề 2"}],
        }
    )
    await generate_rubrics_batch(request, generator)
    owners = [
        c.kwargs["owner_teacher_id"]
        for c in retrieval.retrieve_reference_rubrics.await_args_list
    ]
    assert owners == [TEACHER, TEACHER]


def test_queue_batch_job_carries_owner():
    job = BatchRubricGenerationRequested.model_validate(
        {
            "batchJobId": "22222222-2222-2222-2222-222222222222",
            "ownerTeacherId": TEACHER,
            "questions": [
                {
                    "questionId": "33333333-3333-3333-3333-333333333333",
                    "questionContent": "Đề",
                }
            ],
        }
    )
    assert job.owner_teacher_id == TEACHER


@pytest.mark.asyncio
@pytest.mark.parametrize("vector", [[0.1, 0.2], None])
async def test_retrieval_sql_filters_by_owner_and_hides_legacy_teacher_rubrics(vector):
    service = HybridRetrievalService(embedding_service=AsyncMock(), settings=Settings())
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[])

    await service._retrieve_rubrics_with_vector(
        conn=conn,
        query_text="Đề",
        query_vector=vector,
        subject="Toán",
        grade=9,
        topic=None,
        doc_type=None,
        top_k=3,
        owner_teacher_id=TEACHER,
    )

    sql, *params = conn.fetch.await_args.args
    assert "'ownerTeacherId'" in sql
    assert "'TeacherOfficial'" in sql
    assert params[-1] == TEACHER


@pytest.mark.asyncio
async def test_cache_is_partitioned_by_teacher():
    service = HybridRetrievalService(embedding_service=AsyncMock(), settings=Settings())
    service.embedding_service.embed_query = AsyncMock(return_value=[0.1])
    calls = []

    async def fake_retrieve(**kwargs):
        calls.append(kwargs["owner_teacher_id"])
        return [MagicMock()]

    conn = MagicMock()
    conn.close = AsyncMock()
    service.get_db_connection = AsyncMock(return_value=conn)
    service._retrieve_rubrics_with_vector = fake_retrieve  # type: ignore[method-assign]

    await service.retrieve_reference_rubrics("Đề", owner_teacher_id="teacher-a")
    await service.retrieve_reference_rubrics("Đề", owner_teacher_id="teacher-b")
    await service.retrieve_reference_rubrics("Đề", owner_teacher_id="teacher-a")

    assert calls == ["teacher-a", "teacher-b"]
