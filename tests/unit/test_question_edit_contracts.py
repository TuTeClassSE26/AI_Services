"""Contract tests for question-edit RabbitMQ payloads."""

from uuid import UUID, uuid4

from app.schemas.jobs import JobType
from app.schemas.question_edits import (
    QuestionEditCompleted,
    QuestionEditProposal,
    QuestionEditRequested,
    QuestionEditSnapshot,
)


def test_question_edit_command_serializes_as_camel_case_json() -> None:
    edit_id = uuid4()
    job = QuestionEditRequested(
        job_id=uuid4(),
        edit_id=edit_id,
        question_id=uuid4(),
        prompt="Rút gọn đề",
        snapshot=QuestionEditSnapshot(content="Đề", question_type="MCQ"),
        image_keys=["imports/job/figures/fig.png"],
        preview_key="imports/job/preview.pdf",
        page_number=2,
        bucket="exams",
    )

    payload = job.model_dump(mode="json", by_alias=True)

    assert payload["schemaVersion"] == 1
    assert payload["jobType"] == JobType.QUESTION_EDIT
    assert payload["editId"] == str(edit_id)
    assert payload["imageKeys"] == ["imports/job/figures/fig.png"]
    assert payload["pageNumber"] == 2
    assert UUID(payload["messageId"]) == job.message_id


def test_question_edit_completed_event_omits_image_bytes() -> None:
    event = QuestionEditCompleted(
        job_id=uuid4(),
        edit_id=uuid4(),
        question_id=uuid4(),
        result_json=QuestionEditProposal(
            content="Đề", question_type="ESSAY", choices=[]
        ),
    )
    payload = event.model_dump(mode="json", by_alias=True)
    assert payload["status"] == "completed"
    assert payload["resultJson"]["questionType"] == "ESSAY"
    assert "imageKeys" not in payload
    assert "images" not in payload
