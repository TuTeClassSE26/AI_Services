"""Atomic index replacement and legacy metadata compatibility regressions."""

import copy
import json
from unittest.mock import AsyncMock

import pytest
from app.core.config import Settings
from app.core.exceptions import RetryableJobError
from app.schemas.chunk import DistilledRubricDocument
from app.services.essay_grading.knowledge_base_service import KnowledgeBaseService


class Transaction:
    """Restore the fake connection state when a transaction fails."""

    def __init__(self, connection):
        self.connection = connection

    async def __aenter__(self):
        self.snapshot = copy.deepcopy(self.connection.rows)

    async def __aexit__(self, error_type, error, traceback):
        if error_type is not None:
            self.connection.rows = self.snapshot
            self.connection.rollbacks += 1


class IndexConnection:
    """Execute the index operations against state with nested transaction rollback."""

    def __init__(self, fail_insert=False):
        self.rows = [
            {"docId": "question", "old": True},
            {"doc_id": "question", "old": True},
        ]
        self.fail_insert = fail_insert
        self.rollbacks = 0
        self.close = AsyncMock()
        self.statements = []

    def transaction(self):
        return Transaction(self)

    async def fetchval(self, sql, *arguments):
        self.statements.append(sql)
        if "pg_constraint" in sql:
            return True
        if "information_schema" in sql:
            return False
        if "INSERT INTO knowledge_chunks" in sql:
            self.rows.append(json.loads(arguments[3]))
            if self.fail_insert:
                raise RetryableJobError("write failed")
            return "new-chunk"
        return None

    async def execute(self, sql, *arguments):
        self.statements.append(sql)
        if "DELETE FROM knowledge_chunks" in sql:
            assert all(
                f"->>'{key}'" in sql
                for key in ("docId", "questionId", "doc_id", "question_id")
            )
            before = len(self.rows)
            self.rows = [
                row
                for row in self.rows
                if not any(
                    row.get(key) == arguments[0]
                    for key in ("docId", "questionId", "doc_id", "question_id")
                )
            ]
            return f"DELETE {before - len(self.rows)}"
        return "INSERT 0 1"


@pytest.fixture
def reference():
    return DistilledRubricDocument.model_validate(
        {
            "id": "question",
            "metadata": {"subject": "Math", "grade": 10, "topic": "Algebra"},
            "search_context": {},
            "raw_data": {"raw_problem": "Solve x=2", "official_solution": "x=2"},
            "distilled_rubric": {
                "core_concept": "Equation",
                "final_answer": "x=2",
                "methods": [
                    {
                        "method_id": "method",
                        "checkpoints": [
                            {
                                "step_order": 1,
                                "name": "Solve",
                                "expected_outcome": "x=2",
                            }
                        ],
                    }
                ],
            },
        }
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("fail_insert", [False, True])
async def test_replacement_commits_or_preserves_old_index(reference, fail_insert):
    embedding = AsyncMock()
    embedding.embed_texts.side_effect = lambda texts, **kwargs: [
        [0.0, 1.0] for _ in texts
    ]
    connection = IndexConnection(fail_insert)
    old_rows = copy.deepcopy(connection.rows)
    service = KnowledgeBaseService(embedding, Settings(embedding_dimension=2))
    service.get_connection = AsyncMock(return_value=connection)
    if fail_insert:
        with pytest.raises(RetryableJobError):
            await service.ingest_official_rubric(reference)
        assert connection.rows == old_rows
        assert connection.rollbacks >= 1
    else:
        count = await service.ingest_official_rubric(reference)
        assert len(connection.rows) == count == 2
        assert all(
            row["docId"] == reference.id and "old" not in row for row in connection.rows
        )
        assert any("pg_advisory_xact_lock" in sql for sql in connection.statements)
    service.get_connection.assert_awaited_once()
    connection.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_embedding_failure_never_opens_storage(reference):
    embedding = AsyncMock()
    embedding.embed_texts.side_effect = RetryableJobError("provider unavailable")
    service = KnowledgeBaseService(embedding, Settings())
    service.get_connection = AsyncMock()
    with pytest.raises(RetryableJobError):
        await service.ingest_official_rubric(reference)
    service.get_connection.assert_not_called()
