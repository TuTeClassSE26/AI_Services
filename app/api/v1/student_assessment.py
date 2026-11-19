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
from app.schemas.student_insight import (
    ScopedInsightRequest,
    StructuredAIInsightsResponse,
)
from app.services.student_assessment_comment import generate_comment
from app.services.student_insight_generator import StudentInsightGenerator

router = APIRouter()


@router.post("/comment", response_model=StudentAssessmentCommentResult)
async def comment_on_assessment(
    request: StudentAssessmentCommentRequest,
) -> StudentAssessmentCommentResult:
    """Write the v1 prose comment from numbers the backend already computed."""

    client = OpenAIClient(get_settings())
    try:
        return await generate_comment(request.input, client)
    except (
        PermanentJobError,
        JobValidationError,
        RetryableJobError,
        ExternalServiceError,
    ) as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.post("/comment/v2", response_model=StructuredAIInsightsResponse)
async def comment_on_assessment_v2(
    request: ScopedInsightRequest,
) -> StructuredAIInsightsResponse:
    """Write one scoped v2 insight and map provider failures to HTTP 503."""

    settings = get_settings()
    client = OpenAIClient(settings)
    try:
        generator = StudentInsightGenerator(
            client._require_client(),
            model=settings.openai_chat_model,
        )
        return await generator.generate(request)
    except (
        PermanentJobError,
        JobValidationError,
        RetryableJobError,
        ExternalServiceError,
    ) as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
