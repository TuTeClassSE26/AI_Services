"""HTTP entry for student assessment comments. Numbers come from backend only."""

from fastapi import APIRouter, HTTPException

from app.clients.openai_client import OpenAIClient
from app.core.config import get_settings
from app.core.exceptions import (
    ExternalServiceError,
    JobValidationError,
    PermanentJobError,
    RetryableJobError,
)
from app.schemas.student_assessment import (
    StudentAssessmentCommentRequest,
    StudentAssessmentCommentResult,
)
from app.services.student_assessment_comment import generate_comment

router = APIRouter()


@router.post("/comment", response_model=StudentAssessmentCommentResult)
async def comment_on_assessment(
    request: StudentAssessmentCommentRequest,
) -> StudentAssessmentCommentResult:
    client = OpenAIClient(get_settings())
    try:
        return await generate_comment(request.input, client)
    except (PermanentJobError, JobValidationError, RetryableJobError, ExternalServiceError) as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
