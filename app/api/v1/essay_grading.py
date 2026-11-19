"""API routes for on-demand Teacher-Assisted Essay Grading (Single-Question Co-Pilot)."""

import logging
from collections.abc import Awaitable
from typing import Annotated, TypeVar

from fastapi import APIRouter, Depends, HTTPException, status

from app.clients.mathpix_client import MathpixClient
from app.clients.openai_client import OpenAIClient
from app.core.config import get_settings
from app.core.exceptions import (
    GradingValidationError,
    JobValidationError,
    PermanentJobError,
    RetryableJobError,
)
from app.pipelines.content_processing_pipeline import ContentProcessingPipeline
from app.pipelines.essay_grading_pipeline import EssayGradingPipeline
from app.schemas.essay_grading_http import (
    BatchGenerateRubricsRequest as BatchGenerateRubricsRequest,
)
from app.schemas.essay_grading_http import (
    BatchGenerateRubricsResponse as BatchGenerateRubricsResponse,
)
from app.schemas.essay_grading_http import (
    GenerateRubricRequest as GenerateRubricRequest,
)
from app.schemas.essay_grading_http import (
    IngestOfficialRubricRequest as IngestOfficialRubricRequest,
)
from app.schemas.essay_grading_http import (
    IngestOfficialRubricResponse as IngestOfficialRubricResponse,
)
from app.schemas.essay_grading_http import (
    SingleQuestionGradingRequest as SingleQuestionGradingRequest,
)
from app.schemas.essay_grading_http import (
    SingleQuestionGradingResponse as SingleQuestionGradingResponse,
)
from app.schemas.essay_grading_http import (
    StudentOcrRequest as StudentOcrRequest,
)
from app.schemas.essay_grading_http import (
    StudentOcrResponse as StudentOcrResponse,
)
from app.schemas.essay_grading_http import (
    SubmissionBatchGradingRequest as SubmissionBatchGradingRequest,
)
from app.schemas.essay_grading_http import (
    SubmissionBatchGradingResponse as SubmissionBatchGradingResponse,
)
from app.schemas.essay_grading_http import (
    validate_entity_uuid as validate_entity_uuid,
)
from app.schemas.teacher_reference import (
    ExtractTeacherReferenceRequest,
    ExtractTeacherReferenceResponse,
)
from app.services.essay_grading import http_use_cases as use_cases
from app.services.essay_grading.knowledge_base_service import KnowledgeBaseService
from app.services.essay_grading.retrieval_service import HybridRetrievalService
from app.services.essay_grading.rubric_generator import (
    GeneratedRubricResult,
    RubricGeneratorService,
)
from app.workers.composition import (
    build_knowledge_base_service,
    build_retrieval_service,
)

logger = logging.getLogger(__name__)

ResultT = TypeVar("ResultT")


async def _execute_use_case(operation: Awaitable[ResultT], identity: str) -> ResultT:
    """Map orchestration failures at the HTTP boundary without exposing payloads."""
    try:
        return await operation
    except (JobValidationError, GradingValidationError) as error:
        logger.warning(
            "Essay HTTP validation failed entity_id=%s error=%s: %s",
            identity,
            type(error).__name__,
            error,
        )
        raise HTTPException(
            status_code=400, detail="Invalid essay grading input"
        ) from error
    except RetryableJobError as error:
        raise HTTPException(
            status_code=503, detail="AI dependency temporarily unavailable"
        ) from error
    except PermanentJobError as error:
        raise HTTPException(
            status_code=400, detail="AI request cannot be processed"
        ) from error
    except Exception as error:
        logger.exception("Essay HTTP operation failed entity_id=%s", identity)
        raise HTTPException(status_code=500, detail="AI processing failed") from error


router = APIRouter()


def get_reference_pipeline() -> ContentProcessingPipeline:
    """Reuse image/document processors and durable storage for teacher OCR."""
    from app.workers.composition import build_content_processing_pipeline

    return build_content_processing_pipeline(get_settings())


@router.post(
    "/extract-teacher-reference", response_model=ExtractTeacherReferenceResponse
)
async def extract_teacher_reference(
    request: ExtractTeacherReferenceRequest,
    pipeline: Annotated[ContentProcessingPipeline, Depends(get_reference_pipeline)],
) -> ExtractTeacherReferenceResponse:
    """Internal Backend API; caller must authorize question and object ownership."""
    try:
        return await pipeline.extract_teacher_reference(request)
    except PermanentJobError as error:
        raise HTTPException(
            status_code=400, detail="Invalid teacher reference"
        ) from error
    except RetryableJobError as error:
        raise HTTPException(
            status_code=503, detail="Teacher reference storage unavailable"
        ) from error
    except Exception as error:
        logger.exception(
            "Teacher reference extraction failed job_id=%s", request.job_id
        )
        raise HTTPException(
            status_code=500, detail="Teacher reference extraction failed"
        ) from error


def get_retrieval_service() -> HybridRetrievalService:
    """Compose retrieval for HTTP use cases."""
    return build_retrieval_service(get_settings())


def get_knowledge_base_service() -> KnowledgeBaseService:
    """Compose ingestion for HTTP use cases."""
    return build_knowledge_base_service(get_settings())


def get_mathpix_client() -> MathpixClient:
    """Compose the timeout-configured OCR client for an HTTP request."""
    return MathpixClient(settings=get_settings())


def get_rubric_generator() -> RubricGeneratorService:
    """Compose the rubric generator for an HTTP request."""
    settings = get_settings()
    return RubricGeneratorService(
        retrieval_service=build_retrieval_service(settings),
        llm_client=OpenAIClient(settings=settings),
    )


def get_grading_pipeline() -> EssayGradingPipeline:
    """Compose the essay pipeline for an HTTP request."""
    from app.workers.composition import build_essay_grading_pipeline

    return build_essay_grading_pipeline(settings=get_settings())


@router.post(
    "/generate-rubric",
    response_model=GeneratedRubricResult,
    status_code=status.HTTP_200_OK,
    summary="Generate a standardized pedagogical rubric using RAG + LLM for teacher review",
)
async def generate_rubric(
    request: GenerateRubricRequest,
    generator: Annotated[RubricGeneratorService, Depends(get_rubric_generator)],
) -> GeneratedRubricResult:
    """Delegate the validated request to its use case."""
    return await _execute_use_case(
        use_cases.generate_rubric(request, generator),
        getattr(request, "submission_id", getattr(request, "question_id", "batch")),
    )


@router.post(
    "/generate-rubrics-batch",
    response_model=BatchGenerateRubricsResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate standardized rubrics for ALL essay questions in an assignment",
)
async def generate_rubrics_batch(
    request: BatchGenerateRubricsRequest,
    generator: Annotated[RubricGeneratorService, Depends(get_rubric_generator)],
) -> BatchGenerateRubricsResponse:
    """Delegate the validated request to its use case."""
    return await _execute_use_case(
        use_cases.generate_rubrics_batch(request, generator),
        getattr(request, "submission_id", getattr(request, "question_id", "batch")),
    )


@router.post(
    "/ingest-official-rubric",
    response_model=IngestOfficialRubricResponse,
    status_code=status.HTTP_200_OK,
    summary="Ingest and index an Official Verified Rubric into pgvector Knowledge Base",
)
async def ingest_official_rubric(
    request: IngestOfficialRubricRequest,
    retrieval_service: Annotated[
        HybridRetrievalService, Depends(get_retrieval_service)
    ],
    kb_service: Annotated[KnowledgeBaseService, Depends(get_knowledge_base_service)],
) -> IngestOfficialRubricResponse:
    """Delegate the validated request to its use case."""
    return await _execute_use_case(
        use_cases.ingest_official_rubric(request, retrieval_service, kb_service),
        getattr(request, "submission_id", getattr(request, "question_id", "batch")),
    )


# ==========================================
# 2. SINGLE-QUESTION ESSAY GRADING ON-DEMAND
# ==========================================


@router.post(
    "/evaluate-single-question",
    response_model=SingleQuestionGradingResponse,
    status_code=status.HTTP_200_OK,
    summary="Evaluate a single essay question on-demand for teacher review",
)
async def evaluate_single_question(
    request: SingleQuestionGradingRequest,
    pipeline: Annotated[EssayGradingPipeline, Depends(get_grading_pipeline)],
) -> SingleQuestionGradingResponse:
    """Delegate the validated request to its use case."""
    return await _execute_use_case(
        use_cases.evaluate_single_question(request, pipeline),
        getattr(request, "submission_id", getattr(request, "question_id", "batch")),
    )


@router.post(
    "/evaluate-submission-questions",
    response_model=SubmissionBatchGradingResponse,
    status_code=status.HTTP_200_OK,
    summary="Evaluate all essay questions of a single student in parallel",
)
async def evaluate_submission_questions(
    request: SubmissionBatchGradingRequest,
    pipeline: Annotated[EssayGradingPipeline, Depends(get_grading_pipeline)],
) -> SubmissionBatchGradingResponse:
    """Delegate the validated request to its use case."""
    return await _execute_use_case(
        use_cases.evaluate_submission_questions(request, pipeline),
        getattr(request, "submission_id", getattr(request, "question_id", "batch")),
    )


# ==========================================
# 4. STUDENT ESSAY OCR EXTRACTION ENDPOINT
# ==========================================


@router.post(
    "/ocr-student-answer",
    response_model=StudentOcrResponse,
    status_code=status.HTTP_200_OK,
    summary="OCR and segment a student handwritten answer image into steps",
)
async def ocr_student_answer(
    request: StudentOcrRequest,
    mathpix: Annotated[MathpixClient, Depends(get_mathpix_client)],
) -> StudentOcrResponse:
    """Extract handwritten math solution from an image URL or base64 string.

    Translates handwritten steps into structured ExtractedStudentStep models
    ready to be passed into /evaluate-single-question.
    """
    from app.core.exceptions import ExternalServiceError, JobValidationError
    from app.services.essay_grading.student_ocr_service import extract_student_answer

    try:
        payload = await extract_student_answer(
            request.image_url, request.image_base64, mathpix
        )
        return StudentOcrResponse.model_validate(payload.model_dump())
    except JobValidationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except ExternalServiceError as error:
        logger.warning("Student OCR unavailable question_id=%s", request.question_id)
        raise HTTPException(status_code=503, detail=str(error)) from error
    except Exception as error:
        logger.exception("Student OCR failed question_id=%s", request.question_id)
        raise HTTPException(
            status_code=500, detail="Student answer OCR failed"
        ) from error
