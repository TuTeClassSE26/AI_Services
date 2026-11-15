"""HTTP entry for tagging extracted questions. Student work is not accepted."""

from fastapi import APIRouter, HTTPException

from app.clients.openai_client import OpenAIClient
from app.core.config import get_settings
from app.core.exceptions import (
    ExternalServiceError,
    JobValidationError,
    PermanentJobError,
    RetryableJobError,
)
from app.schemas.question_tagging import QuestionTaggingRequest, QuestionTaggingResult
from app.services.question_tagging import tag_questions

router = APIRouter()


@router.post("/tag", response_model=QuestionTaggingResult)
async def tag_extracted_questions(
    request: QuestionTaggingRequest,
) -> QuestionTaggingResult:
    """Tag extracted question stems and map provider failures to HTTP 503."""

    client = OpenAIClient(get_settings())
    try:
        return await tag_questions(request, client)
    except (
        PermanentJobError,
        JobValidationError,
        RetryableJobError,
        ExternalServiceError,
    ) as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
