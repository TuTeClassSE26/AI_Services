"""Unit tests for RabbitMQ topology declarations."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from app.core.config import Settings
from app.messaging.topology import declare_topology
from app.schemas.essay_grading import (
    ESSAY_GRADING_REQUESTED_ROUTING_KEY,
    RUBRIC_BATCH_GENERATION_REQUESTED_ROUTING_KEY,
    SubmissionGradingRequested,
)
from app.workers.runtime import WorkerRuntime


@pytest.mark.asyncio
async def test_declare_topology_binds_rubric_generate_batch() -> None:
    settings = Settings()

    # Mock channel and exchanges
    mock_channel = AsyncMock()

    mock_command_exchange = AsyncMock(name="command_exchange")
    mock_event_exchange = AsyncMock(name="event_exchange")
    mock_retry_exchange = AsyncMock(name="retry_exchange")
    mock_dl_exchange = AsyncMock(name="dead_letter_exchange")

    mock_channel.declare_exchange.side_effect = [
        mock_command_exchange,
        mock_event_exchange,
        mock_retry_exchange,
        mock_dl_exchange,
    ]

    mock_exam_import_queue = AsyncMock(name="exam_import_queue")
    mock_exam_import_retry_queue = AsyncMock(name="exam_import_retry_queue")
    mock_content_process_queue = AsyncMock(name="content_process_queue")
    mock_content_process_retry_queue = AsyncMock(name="content_process_retry_queue")
    mock_question_edit_queue = AsyncMock(name="question_edit_queue")
    mock_question_edit_retry_queue = AsyncMock(name="question_edit_retry_queue")
    mock_document_preview_queue = AsyncMock(name="document_preview_queue")
    mock_document_preview_retry_queue = AsyncMock(name="document_preview_retry_queue")
    mock_assignment_generation_queue = AsyncMock(name="assignment_generation_queue")
    mock_assignment_generation_retry_queue = AsyncMock(
        name="assignment_generation_retry_queue"
    )
    mock_dl_queue = AsyncMock(name="dl_queue")
    mock_essay_grading_queue = AsyncMock(name="essay_grading_queue")
    mock_essay_grading_retry_queue = AsyncMock(name="essay_grading_retry_queue")
    mock_visual_generate_queue = AsyncMock(name="visual_generate_queue")
    mock_visual_generate_retry_queue = AsyncMock(name="visual_generate_retry_queue")

    mock_channel.declare_queue.side_effect = [
        mock_exam_import_queue,
        mock_exam_import_retry_queue,
        mock_content_process_queue,
        mock_content_process_retry_queue,
        mock_question_edit_queue,
        mock_question_edit_retry_queue,
        mock_document_preview_queue,
        mock_document_preview_retry_queue,
        mock_assignment_generation_queue,
        mock_assignment_generation_retry_queue,
        mock_dl_queue,
        mock_essay_grading_queue,
        mock_essay_grading_retry_queue,
        mock_visual_generate_queue,
        mock_visual_generate_retry_queue,
    ]

    # Execute declare_topology
    topology = await declare_topology(mock_channel, settings)

    assert topology.essay_grading_queue == mock_essay_grading_queue
    assert topology.essay_grading_retry_queue == mock_essay_grading_retry_queue
    mock_essay_grading_queue.unbind.assert_any_await(
        mock_command_exchange, routing_key="essay.grading.#"
    )
    mock_essay_grading_queue.unbind.assert_any_await(
        mock_event_exchange, routing_key="essay.grading.#"
    )

    # Extract routing keys passed to bind
    bound_routing_keys = [
        (
            c.kwargs.get("routing_key")
            if "routing_key" in c.kwargs
            else (
                c[1].get("routing_key")
                if len(c) > 1 and isinstance(c[1], dict)
                else None
            )
        )
        for c in mock_essay_grading_queue.bind.call_args_list
    ]

    assert RUBRIC_BATCH_GENERATION_REQUESTED_ROUTING_KEY in bound_routing_keys
    assert "rubric.generate.batch" in bound_routing_keys
    assert "ai.rubric.generate.batch" in bound_routing_keys

    retry_bound_keys = [
        (
            c.kwargs.get("routing_key")
            if "routing_key" in c.kwargs
            else (
                c[1].get("routing_key")
                if len(c) > 1 and isinstance(c[1], dict)
                else None
            )
        )
        for c in mock_essay_grading_retry_queue.bind.call_args_list
    ]
    assert "rubric.generate.batch" in retry_bound_keys


def test_worker_runtime_routes_legacy_essay_key_to_submission_batch_handler() -> None:
    runtime = WorkerRuntime(Settings())
    handler = MagicMock()

    runtime.register_essay_grading_handler(handler)

    registration = runtime._essay_consumer._handlers[
        ESSAY_GRADING_REQUESTED_ROUTING_KEY
    ]
    assert registration.message_model is SubmissionGradingRequested
    assert registration.handler == handler.handle_submission_batch
    assert (
        registration.failure_handler == handler.handle_submission_batch_terminal_failure
    )
