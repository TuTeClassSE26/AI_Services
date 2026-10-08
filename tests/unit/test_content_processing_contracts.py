"""Contract tests for content-processing commands and processed.json."""

from uuid import UUID, uuid4

from app.schemas.content_processing import (
    AttachmentKind,
    AttachmentProcessingStatus,
    ContentProcessRequested,
    ProcessedAnswer,
    ProcessedContent,
    ProcessedFigure,
    ProcessedFileAttachment,
    SourceAnswer,
    SourceAttachment,
)
from app.schemas.exam_imports import ObjectStorageReference
from app.schemas.jobs import JobType


def test_content_process_command_serializes_as_camel_case_json() -> None:
    attachment_id = uuid4()
    job = ContentProcessRequested(
        assignment_id=uuid4(),
        question_id=uuid4(),
        attempt_id=uuid4(),
        student_answer=SourceAnswer(
            text="Ta có AB = AC",
            attachments=[
                SourceAttachment(
                    attachment_id=attachment_id,
                    order_index=0,
                    kind=AttachmentKind.IMAGE,
                    source=ObjectStorageReference(key="submissions/a.jpg"),
                    file_name="a.jpg",
                    content_type="image/jpeg",
                )
            ],
        ),
    )

    payload = job.model_dump(mode="json", by_alias=True)

    assert payload["schemaVersion"] == 1
    assert payload["jobType"] == JobType.CONTENT_PROCESS
    assert payload["studentAnswer"]["text"] == "Ta có AB = AC"
    assert payload["studentAnswer"]["attachments"][0]["orderIndex"] == 0
    assert payload["studentAnswer"]["attachments"][0]["kind"] == "image"
    assert UUID(payload["studentAnswer"]["attachments"][0]["attachmentId"]) == (
        attachment_id
    )


def test_processed_image_uses_mmd_and_figures_not_blocks() -> None:
    content = ProcessedContent(
        job_id=uuid4(),
        assignment_id=uuid4(),
        question_id=uuid4(),
        attempt_id=uuid4(),
        student=ProcessedAnswer(
            text="intro",
            attachments=[
                ProcessedFileAttachment(
                    attachment_id=uuid4(),
                    order_index=0,
                    kind="image",
                    original=ObjectStorageReference(key="img.png"),
                    file_name="img.png",
                    status=AttachmentProcessingStatus.READY,
                    mmd="before\n\n![](diagram_01.png)\n\nafter",
                    figures=[
                        ProcessedFigure(
                            filename="diagram_01.png",
                            file=ObjectStorageReference(key="content/j/crops/d.png"),
                        )
                    ],
                    confidence=0.8,
                )
            ],
        ),
    )

    dumped = content.model_dump(mode="json", by_alias=True)
    attachment = dumped["student"]["attachments"][0]
    assert dumped["processingVersion"] == "content-process-v2"
    assert attachment["kind"] == "image"
    assert attachment["mmd"] == "before\n\n![](diagram_01.png)\n\nafter"
    assert attachment["figures"][0]["filename"] == "diagram_01.png"
    assert "blocks" not in attachment
    assert "polygon" not in attachment
    assert "lineCount" not in attachment
    assert "ocr" not in attachment
