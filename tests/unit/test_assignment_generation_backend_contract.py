"""Ensure BackEnd outbox payload shape is accepted by AI assignment contracts."""

from datetime import UTC, datetime
from uuid import uuid4

from app.schemas.assignment_generation import AssignmentGenerationRequested
from app.schemas.jobs import JobType


def test_backend_outbox_payload_parses_as_assignment_generation_requested() -> None:
    job_id = uuid4()
    message_id = uuid4()
    payload = {
        "schemaVersion": 1,
        "messageId": str(message_id),
        "jobId": str(job_id),
        "jobType": "ai.assignment.generate",
        "correlationId": str(job_id),
        "requestedAt": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "request": {
            "subject": "Toán",
            "grade": 10,
            "chapter": "Chương 6",
            "topics": ["Phương trình bậc hai"],
            "questionCount": 6,
            "questionDistribution": {"mcq": 5, "trueFalse": 0, "essay": 1},
            "difficultyDistribution": {"easy": 0.2, "medium": 0.6, "hard": 0.2},
            "totalScore": 10,
        },
    }

    parsed = AssignmentGenerationRequested.model_validate(payload)

    assert parsed.job_id == job_id
    assert parsed.message_id == message_id
    assert parsed.job_type == JobType.ASSIGNMENT_GENERATE
    assert parsed.request.subject == "Toán"
    assert parsed.request.grade == 10
    assert parsed.request.question_distribution.true_false == 0
    assert parsed.request.question_distribution.mcq == 5
    assert parsed.request.question_distribution.essay == 1
    assert parsed.request.question_count == 6
