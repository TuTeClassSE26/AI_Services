"""HTTP entry for learning path content. The Backend owns the plan and all numbers."""

from fastapi import APIRouter, HTTPException

from app.clients.openai_client import OpenAIClient
from app.core.config import get_settings
from app.core.exceptions import (
    ExternalServiceError,
    JobValidationError,
    PermanentJobError,
    RetryableJobError,
)
from app.schemas.learning_paths import (
    LearningPathContentRequest,
    LearningPathContentResult,
    LearningPathHintRequest,
    LearningPathHintResult,
    LearningPathQuestionRequest,
    LearningPathQuestionResult,
)
from app.services.learning_path_content import generate_learning_path_content
from app.services.learning_path_extras import (
    QuestionPipeline,
    generate_hints,
    generate_questions,
)

router = APIRouter()

_AI_ERRORS = (
    PermanentJobError,
    JobValidationError,
    RetryableJobError,
    ExternalServiceError,
)


@router.post("/content", response_model=LearningPathContentResult)
async def generate_content(
    request: LearningPathContentRequest,
) -> LearningPathContentResult:
    """Write flashcards and session texts for an already planned path."""
    client = OpenAIClient(get_settings())
    try:
        return await generate_learning_path_content(request, client)
    except _AI_ERRORS as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.post("/hints", response_model=LearningPathHintResult)
async def generate_question_hints(
    request: LearningPathHintRequest,
) -> LearningPathHintResult:
    """Write step-by-step hints that never reveal the answer."""
    client = OpenAIClient(get_settings())
    try:
        return await generate_hints(request, client)
    except _AI_ERRORS as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


def build_question_pipeline() -> QuestionPipeline:
    """Same pipeline the assignment worker uses (imported lazily: it pulls RAG deps)."""
    from app.workers.composition import build_assignment_generation_pipeline

    return build_assignment_generation_pipeline(get_settings())


@router.post("/questions", response_model=LearningPathQuestionResult)
async def generate_gap_questions(
    request: LearningPathQuestionRequest,
) -> LearningPathQuestionResult:
    """Generate verified MCQs for activities that lack bank questions."""
    try:
        return await generate_questions(request, build_question_pipeline())
    except _AI_ERRORS as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
