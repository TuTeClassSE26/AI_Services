"""Verify OCR and rubric failures cannot become fabricated successful work."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.core.exceptions import (
    ExternalServiceError,
    JobValidationError,
    RetryableJobError,
)
from app.services.essay_grading.rubric_generator import RubricGeneratorService
from app.services.essay_grading.student_ocr_service import extract_student_answer


@pytest.mark.asyncio
async def test_ocr_preserves_zero_confidence() -> None:
    client = MagicMock()
    client.process_image = AsyncMock(
        return_value=SimpleNamespace(text="x = 2", latex=None, confidence=0)
    )
    result = await extract_student_answer(None, "aW1hZ2U=", client)
    assert result.raw_text == "x = 2"
    assert result.confidence == 0
    assert result.student_steps[0].confidence == 0


@pytest.mark.asyncio
async def test_empty_ocr_fails() -> None:
    # Blank/unreadable image is an input problem (HTTP 422), not a server fault.
    client = MagicMock()
    client.process_image = AsyncMock(
        return_value=SimpleNamespace(text="", latex=None, confidence=1)
    )
    with pytest.raises(JobValidationError):
        await extract_student_answer(None, "aW1hZ2U=", client)


@pytest.mark.asyncio
async def test_missing_image_fails_before_provider_call() -> None:
    client = MagicMock()
    client.process_image = AsyncMock()
    with pytest.raises(JobValidationError):
        await extract_student_answer(None, None, client)
    client.process_image.assert_not_awaited()


@pytest.mark.asyncio
async def test_provider_failure_is_preserved() -> None:
    # Transient provider failure surfaces as ExternalServiceError (HTTP 503).
    client = MagicMock()
    client.process_image = AsyncMock(side_effect=RetryableJobError("timeout"))
    with pytest.raises(ExternalServiceError):
        await extract_student_answer(None, "aW1hZ2U=", client)


@pytest.mark.asyncio
async def test_rubric_provider_failure_does_not_fabricate_rubric() -> None:
    retrieval = MagicMock()
    retrieval.retrieve_reference_rubrics = AsyncMock(return_value=[])
    llm = MagicMock()
    llm.create_structured_completion = AsyncMock(
        side_effect=RetryableJobError("timeout")
    )
    generator = RubricGeneratorService(retrieval, llm)
    with pytest.raises(RetryableJobError):
        await generator.generate_rubric_for_question(
            raw_problem="x + 1 = 2", question_id="synthetic"
        )
