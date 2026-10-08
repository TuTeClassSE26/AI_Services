"""Unit tests for question-edit completed/failed events."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.schemas.question_edits import (
    QUESTION_EDIT_COMPLETED_ROUTING_KEY,
    QUESTION_EDIT_FAILED_ROUTING_KEY,
    QuestionEditChoiceProposal,
    QuestionEditCompleted,
    QuestionEditFailed,
    QuestionEditProposal,
    QuestionEditRequested,
    QuestionEditSnapshot,
)
from app.workers.handlers.question_edit_handler import QuestionEditHandler


class _FakeEditor:
    def __init__(self, proposal: QuestionEditProposal) -> None:
        self.proposal = proposal

    async def edit(self, command: QuestionEditRequested) -> QuestionEditProposal:
        return self.proposal


def _proposal() -> QuestionEditProposal:
    return QuestionEditProposal(
        content="Đề mới",
        question_type="MCQ",
        explanation=None,
        warning=None,
        choices=[
            QuestionEditChoiceProposal(label="A", content="1", is_correct=True),
            QuestionEditChoiceProposal(label="B", content="2", is_correct=False),
        ],
    )


def _command() -> QuestionEditRequested:
    return QuestionEditRequested(
        edit_id=uuid4(),
        question_id=uuid4(),
        prompt="Rút gọn đề",
        snapshot=QuestionEditSnapshot(content="Đề cũ", question_type="MCQ"),
        image_keys=[],
    )


@pytest.mark.asyncio
async def test_handler_publishes_completed_json_without_images() -> None:
    publisher = AsyncMock()
    handler = QuestionEditHandler(_FakeEditor(_proposal()), publisher)

    await handler.handle(_command())

    publisher.publish.assert_awaited_once()
    routing_key, event = publisher.publish.await_args.args
    assert routing_key == QUESTION_EDIT_COMPLETED_ROUTING_KEY
    assert isinstance(event, QuestionEditCompleted)
    payload = event.model_dump(mode="json", by_alias=True)
    assert "imageKeys" not in payload
    assert payload["resultJson"]["content"] == "Đề mới"


@pytest.mark.asyncio
async def test_handler_publishes_failed_event_on_terminal_failure() -> None:
    publisher = AsyncMock()
    handler = QuestionEditHandler(_FakeEditor(_proposal()), publisher)
    command = _command()

    await handler.handle_terminal_failure(command, RuntimeError("vision failed"))

    routing_key, event = publisher.publish.await_args.args
    assert routing_key == QUESTION_EDIT_FAILED_ROUTING_KEY
    assert isinstance(event, QuestionEditFailed)
    assert event.error_code == "RuntimeError"
