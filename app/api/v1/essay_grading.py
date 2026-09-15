"""API routes for on-demand Teacher-Assisted Essay Grading (Single-Question Co-Pilot)."""

import logging
from typing import Literal
from fastapi import APIRouter, HTTPException, status
from pydantic import Field

from app.schemas.common import APIModel
from app.schemas.chunk import SemanticCheckpoint, SolutionMethod
from app.schemas.essay_grading import (
    EssayGradingResult,
    ExtractedStudentStep,
    ReviewRiskLevel,
    StepEvaluation,
    StepEvaluationStatus,
    VerifierType,
)
from app.services.essay_grading.llm_adjudicator import LLMAdjudicator
from app.services.essay_grading.retrieval_service import HybridRetrievalService
from app.services.essay_grading.step_alignment_service import StepAlignmentService
from app.clients.openai_client import OpenAIClient
from app.core.config import get_settings

logger = logging.getLogger(__name__)

router = APIRouter()


class SingleQuestionGradingRequest(APIModel):
    """Payload sent by C# Backend when Teacher clicks 'AI Chấm Hộ' for a single question."""

    submission_id: str = Field(..., description="ID of the student's submission")
    question_id: str = Field(..., description="ID of the specific essay question")
    raw_problem: str = Field(..., description="The problem text and LaTeX formulation")
    max_score: float = Field(default=1.0, gt=0.0, description="Max score configured by teacher for this question")
    
    # Input format: either direct text/steps or raw answer text
    student_answer_text: str | None = Field(
        default=None,
        description="Raw or OCR text/LaTeX of the student's solution"
    )
    student_steps: list[ExtractedStudentStep] | None = Field(
        default=None,
        description="Pre-segmented student steps (if available from frontend or OCR)"
    )
    
    # Reference / Barem context (Optional: if C# backend passes teacher's custom rubric checkpoints)
    reference_method: SolutionMethod | None = Field(
        default=None,
        description="Specific solution method & rubric checkpoints to grade against"
    )


class SingleQuestionGradingResponse(APIModel):
    """Synchronous response for Teacher Review UI."""

    status: Literal["success", "error"] = "success"
    submission_id: str
    question_id: str
    result: EssayGradingResult


@router.post(
    "/evaluate-single-question",
    response_model=SingleQuestionGradingResponse,
    status_code=status.HTTP_200_OK,
    summary="Evaluate a single essay question on-demand for teacher review",
)
async def evaluate_single_question(
    request: SingleQuestionGradingRequest,
) -> SingleQuestionGradingResponse:
    """Synchronous endpoint called when teacher clicks 'Soi câu này bằng AI'.
    
    Executes Tier 1 (Deterministic check) with Tier 2 (LLM Adjudicator) escalation
    and returns immediate score breakdown + step-by-step pedagogical feedback.
    """
    try:
        # 1. Chuẩn bị danh sách student_steps từ input
        extracted_steps: list[ExtractedStudentStep] = []
        if request.student_steps:
            extracted_steps = request.student_steps
        elif request.student_answer_text:
            lines = [line.strip() for line in request.student_answer_text.split("\n") if line.strip()]
            for idx, line in enumerate(lines):
                extracted_steps.append(
                    ExtractedStudentStep(
                        step_index=idx + 1,
                        raw_text=line,
                        latex_content=line if "$" in line else None,
                        confidence=1.0,
                    )
                )
        else:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Either student_answer_text or student_steps must be provided.",
            )

        # 2. RAG Retrieval tìm Barem chuẩn trong PostgreSQL (pgvector)
        settings = get_settings()
        ref_method = request.reference_method
        matched_raw_problem = request.raw_problem

        if not ref_method:
            try:
                retrieval_service = HybridRetrievalService(settings=settings)
                rubrics = await retrieval_service.retrieve_reference_rubrics(
                    query_text=request.raw_problem,
                    top_k=1,
                )
                if rubrics:
                    matched = rubrics[0]
                    logger.info(
                        "RAG Matched Rubric %s (score=%.4f) for question=%s",
                        matched.chunk_id,
                        matched.final_score,
                        request.question_id,
                    )
                    ref_method = SolutionMethod(
                        method_id=matched.payload.method_id or "M01",
                        method_name=matched.payload.method_name or "Phương pháp chuẩn",
                        checkpoints=matched.payload.checkpoints,
                    )
                    if matched.payload.raw_problem:
                        matched_raw_problem = matched.payload.raw_problem
            except Exception as e:
                logger.warning("RAG retrieval failed: %s. Using default fallback checkpoints.", e)

        if not ref_method:
            ref_method = SolutionMethod(
                method_id="DEFAULT_METHOD",
                method_name="Phương pháp chuẩn",
                is_primary=True,
                checkpoints=[
                    SemanticCheckpoint(
                        step_order=1,
                        name="Biến đổi ban đầu & Điều kiện",
                        expected_outcome="Thiết lập phương trình hoặc đạo hàm đúng",
                        is_mandatory=True,
                    ),
                    SemanticCheckpoint(
                        step_order=2,
                        name="Tính toán nghiệm / Biến đổi đại số",
                        expected_outcome="Tìm được các giá trị nghiệm trung gian",
                        is_mandatory=True,
                    ),
                    SemanticCheckpoint(
                        step_order=3,
                        name="Kiểm tra điều kiện & Kết luận",
                        expected_outcome="Kết luận đáp số chính xác",
                        is_mandatory=True,
                    ),
                ],
            )

        # 3. Khởi tạo Gradier Engine (StepAlignmentService + LLMAdjudicator)
        llm_client = OpenAIClient(settings=settings)
        adjudicator = LLMAdjudicator(llm_client=llm_client)
        alignment_service = StepAlignmentService(adjudicator=adjudicator)

        # 4. Chạy Cascading Evaluation (Tier 1 Fast -> Tier 2 LLM Adjudication)
        grading_result: EssayGradingResult = await alignment_service.evaluate_steps_tiered(
            raw_problem=matched_raw_problem,
            student_steps=extracted_steps,
            reference_method=ref_method,
            max_possible_score=request.max_score,
            submission_id=request.submission_id,
            question_id=request.question_id,
        )

        return SingleQuestionGradingResponse(
            status="success",
            submission_id=request.submission_id,
            question_id=request.question_id,
            result=grading_result,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error evaluating single question submission_id=%s question_id=%s", request.submission_id, request.question_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"AI Essay Grading failed: {str(e)}",
        ) from e


class SubmissionBatchGradingRequest(APIModel):
    """Payload when teacher clicks 'Chấm toàn bộ bài tự luận của học sinh này'."""

    submission_id: str = Field(..., description="ID of the student's submission")
    questions: list[SingleQuestionGradingRequest] = Field(
        ...,
        min_length=1,
        description="List of essay questions within this submission to be graded",
    )


class SubmissionBatchGradingResponse(APIModel):
    """Response containing grading results for all requested questions in the submission."""

    status: Literal["success", "error"] = "success"
    submission_id: str
    total_questions: int
    results: list[EssayGradingResult]


@router.post(
    "/evaluate-submission-questions",
    response_model=SubmissionBatchGradingResponse,
    status_code=status.HTTP_200_OK,
    summary="Evaluate all essay questions of a single student in parallel",
)
async def evaluate_submission_questions(
    request: SubmissionBatchGradingRequest,
) -> SubmissionBatchGradingResponse:
    """Synchronous batch endpoint for Action Level 2.
    
    Runs grading for all essay questions belonging to one student concurrently
    using asyncio.gather to minimize latency (typically finishes within 2-3s).
    """
    import asyncio

    settings = get_settings()
    llm_client = OpenAIClient(settings=settings)
    adjudicator = LLMAdjudicator(llm_client=llm_client)
    alignment_service = StepAlignmentService(adjudicator=adjudicator)

    async def _grade_item(q_req: SingleQuestionGradingRequest) -> EssayGradingResult:
        # Chuẩn bị steps
        extracted_steps: list[ExtractedStudentStep] = []
        if q_req.student_steps:
            extracted_steps = q_req.student_steps
        elif q_req.student_answer_text:
            lines = [line.strip() for line in q_req.student_answer_text.split("\n") if line.strip()]
            for idx, line in enumerate(lines):
                extracted_steps.append(
                    ExtractedStudentStep(
                        step_index=idx + 1,
                        raw_text=line,
                        latex_content=line if "$" in line else None,
                        confidence=1.0,
                    )
                )
        else:
            extracted_steps = [
                ExtractedStudentStep(
                    step_index=1,
                    raw_text="Không có bài làm",
                    confidence=0.0,
                )
            ]

        ref_method = q_req.reference_method
        matched_raw_problem = q_req.raw_problem

        if not ref_method:
            try:
                retrieval_service = HybridRetrievalService(settings=settings)
                rubrics = await retrieval_service.retrieve_reference_rubrics(
                    query_text=q_req.raw_problem,
                    top_k=1,
                )
                if rubrics:
                    matched = rubrics[0]
                    logger.info(
                        "RAG Matched Rubric %s (score=%.4f) for submission question=%s",
                        matched.chunk_id,
                        matched.final_score,
                        q_req.question_id,
                    )
                    ref_method = SolutionMethod(
                        method_id=matched.payload.method_id or "M01",
                        method_name=matched.payload.method_name or "Phương pháp chuẩn",
                        checkpoints=matched.payload.checkpoints,
                    )
                    if matched.payload.raw_problem:
                        matched_raw_problem = matched.payload.raw_problem
            except Exception as e:
                logger.warning(
                    "RAG retrieval failed for batch question %s: %s. Using default fallback checkpoints.",
                    q_req.question_id,
                    e,
                )

        if not ref_method:
            ref_method = SolutionMethod(
                method_id="DEFAULT_METHOD",
                method_name="Phương pháp chuẩn",
                is_primary=True,
                checkpoints=[
                    SemanticCheckpoint(step_order=1, name="Biến đổi & Điều kiện", expected_outcome="Đúng", is_mandatory=True),
                    SemanticCheckpoint(step_order=2, name="Tính toán", expected_outcome="Đúng", is_mandatory=True),
                    SemanticCheckpoint(step_order=3, name="Kết luận", expected_outcome="Đúng", is_mandatory=True),
                ],
            )

        return await alignment_service.evaluate_steps_tiered(
            raw_problem=matched_raw_problem,
            student_steps=extracted_steps,
            reference_method=ref_method,
            max_possible_score=q_req.max_score,
            submission_id=request.submission_id,
            question_id=q_req.question_id,
        )

    try:
        tasks = [_grade_item(q) for q in request.questions]
        results = await asyncio.gather(*tasks)

        return SubmissionBatchGradingResponse(
            status="success",
            submission_id=request.submission_id,
            total_questions=len(results),
            results=list(results),
        )
    except Exception as e:
        logger.exception("Error in batch grading submission_id=%s", request.submission_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Batch Essay Grading failed: {str(e)}",
        ) from e
