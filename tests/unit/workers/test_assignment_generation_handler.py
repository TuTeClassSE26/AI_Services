from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.schemas.assignment_generation import AssignmentGenerationResult, GeneratedEssay
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
from app.workers.handlers.assignment_generation_handler import (
    AssignmentGenerationHandler,
)


@pytest.mark.asyncio
async def test_completed_event_removes_hidden_controls_from_nested_rubric() -> None:
    question = GeneratedEssay(
        sequence=1,
        stem="Giải bài toán tuyến tính.",
        difficulty="easy",
        score=1.0,
        verification_status="passed",
        solution_method=SolutionMethod(
            method_name="Giải b\x00ài toán",
            checkpoints=[
                SemanticCheckpoint(
                    name="Lập\x01 hệ",
                    expected_outcome="x = 1\x11",
                )
            ],
        ),
        common_pitfalls=["Quên\x00 điều kiện"],
    )
    pipeline = SimpleNamespace(
        run=AsyncMock(return_value=AssignmentGenerationResult(questions=[question]))
    )
    publisher = SimpleNamespace(publish=AsyncMock())
    job = SimpleNamespace(request=object(), job_id=uuid4(), correlation_id=str(uuid4()))

    await AssignmentGenerationHandler(pipeline, publisher).handle(job)

    completed = publisher.publish.call_args.args[1]
    assert completed.questions[0].solution_method.method_name == "Giải bài toán"
    assert completed.questions[0].solution_method.checkpoints[0].name == "Lập hệ"
    assert completed.questions[0].common_pitfalls == ["Quên điều kiện"]
    assert "\\u0000" not in completed.model_dump_json()
