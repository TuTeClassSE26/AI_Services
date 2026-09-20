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
    LessonContext,
    ReviewRiskLevel,
    StepEvaluation,
    StepEvaluationStatus,
    VerifierType,
)
from app.services.essay_grading.llm_adjudicator import LLMAdjudicator
from app.services.essay_grading.retrieval_service import HybridRetrievalService
from app.services.essay_grading.step_alignment_service import StepAlignmentService
from app.services.essay_grading.rubric_generator import GeneratedRubricResult, RubricGeneratorService
from app.clients.openai_client import OpenAIClient
from app.core.config import get_settings

logger = logging.getLogger(__name__)

router = APIRouter()


class GenerateRubricRequest(APIModel):
    """Payload sent by C# Backend when Teacher clicks 'Tự động tạo Barem bằng AI' cho 1 câu."""

    question_id: str = Field(..., description="ID of the essay question in C# Backend")
    raw_problem: str = Field(..., description="The problem text and LaTeX formulation")
    subject: str = Field(default="Toán", description="Môn học")
    grade: int = Field(default=10, ge=1, le=12, description="Khối lớp")
    topic: str | None = Field(default=None, description="Tên chương hoặc chủ đề bài toán")
    lesson_context: LessonContext | None = Field(default=None, description="Thông tin buổi học từ bảng Lessons")


class BatchGenerateRubricsRequest(APIModel):
    """Payload sent by C# Backend when Teacher clicks 'Tự động tạo Barem cho TOÀN BỘ ĐỀ THI'."""

    assignment_id: str = Field(..., description="ID of the assignment")
    questions: list[GenerateRubricRequest] = Field(..., min_length=1, description="List of essay questions to generate rubrics for")
    lesson_context: LessonContext | None = Field(default=None, description="Thông tin buổi học áp dụng chung cho cả đề thi")


class BatchGenerateRubricsResponse(APIModel):
    """Response containing generated rubrics for all requested questions in the assignment."""

    status: Literal["success", "error"] = "success"
    assignment_id: str
    total_generated: int
    rubrics: list[GeneratedRubricResult]


@router.post(
    "/generate-rubric",
    response_model=GeneratedRubricResult,
    status_code=status.HTTP_200_OK,
    summary="Generate a standardized pedagogical rubric using RAG + LLM for teacher review",
)
async def generate_rubric(
    request: GenerateRubricRequest,
) -> GeneratedRubricResult:
    """Endpoint called when Teacher/Backend creates an essay question and requests AI-generated Rubric."""
    try:
        settings = get_settings()
        retrieval_service = HybridRetrievalService(settings=settings)
        llm_client = OpenAIClient(settings=settings)
        generator = RubricGeneratorService(
            retrieval_service=retrieval_service,
            llm_client=llm_client,
        )

        return await generator.generate_rubric_for_question(
            raw_problem=request.raw_problem,
            question_id=request.question_id,
            subject=request.subject,
            grade=request.grade,
            topic=request.topic,
            lesson_context=request.lesson_context,
        )
    except Exception as e:
        logger.exception("Error generating rubric for question_id=%s: %s", request.question_id, e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Rubric generation failed: {str(e)}",
        ) from e


@router.post(
    "/generate-rubrics-batch",
    response_model=BatchGenerateRubricsResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate standardized rubrics for ALL essay questions in an assignment",
)
async def generate_rubrics_batch(
    request: BatchGenerateRubricsRequest,
) -> BatchGenerateRubricsResponse:
    """Endpoint called when Teacher clicks 'Tạo barem cho toàn bộ đề thi'."""
    try:
        settings = get_settings()
        retrieval_service = HybridRetrievalService(settings=settings)
        llm_client = OpenAIClient(settings=settings)
        generator = RubricGeneratorService(
            retrieval_service=retrieval_service,
            llm_client=llm_client,
        )

        generated_rubrics: list[GeneratedRubricResult] = []
        for q in request.questions:
            effective_lesson = q.lesson_context or request.lesson_context
            res = await generator.generate_rubric_for_question(
                raw_problem=q.raw_problem,
                question_id=q.question_id,
                subject=q.subject,
                grade=q.grade,
                topic=q.topic,
                lesson_context=effective_lesson,
            )
            generated_rubrics.append(res)

        return BatchGenerateRubricsResponse(
            status="success",
            assignment_id=request.assignment_id,
            total_generated=len(generated_rubrics),
            rubrics=generated_rubrics,
        )
    except Exception as e:
        logger.exception("Error in batch rubric generation for assignment_id=%s: %s", request.assignment_id, e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Batch rubric generation failed: {str(e)}",
        ) from e


# ==========================================
# 2. SINGLE-QUESTION ESSAY GRADING ON-DEMAND
# ==========================================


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
    lesson_context: LessonContext | None = Field(
        default=None,
        description="Thông tin buổi học từ bảng Lessons để bổ trợ RAG khi chưa có Barem",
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

        # 2. Khởi tạo Gradier Engine & Services
        settings = get_settings()
        llm_client = OpenAIClient(settings=settings)
        ref_method = request.reference_method
        matched_raw_problem = request.raw_problem
        is_auto_generated = False
        warning_msg = None

        # Nếu chưa có Barem: Kích hoạt Fallback RAG + LLM Rubric Synthesis và LƯU VÀO DATABASE
        if not ref_method:
            is_auto_generated = True
            lesson_info_str = f"bài học '{request.lesson_context.lesson_title}'" if (request.lesson_context and request.lesson_context.lesson_title) else "SGK"
            warning_msg = f"⚠️ Câu hỏi này chưa có Barem chính thức của Giáo viên. AI đã tự động tham khảo tri thức từ {lesson_info_str} để tạo barem tạm thời và chấm điểm. Thầy/Cô vui lòng kiểm tra lại trước khi công bố điểm."
            
            try:
                retrieval_service = HybridRetrievalService(settings=settings)
                rubric_generator = RubricGeneratorService(
                    retrieval_service=retrieval_service,
                    llm_client=llm_client,
                )
                logger.info(
                    "Câu hỏi %s chưa có Barem. Kích hoạt Fallback RAG + LLM (LessonContext=%s) để sinh Barem mới...",
                    request.question_id,
                    request.lesson_context.lesson_title if request.lesson_context else None,
                )
                generated_rubric = await rubric_generator.generate_rubric_for_question(
                    raw_problem=request.raw_problem,
                    question_id=request.question_id,
                    subject=request.lesson_context.subject if request.lesson_context else "Toán",
                    grade=request.lesson_context.grade if request.lesson_context else 10,
                    lesson_context=request.lesson_context,
                )
                ref_method = generated_rubric.solution_method
                
                # Tự động lưu Barem mới sinh vào Database để tái sử dụng cho các lần chấm sau
                await rubric_generator.save_rubric_to_database(
                    question_id=request.question_id,
                    rubric_result=generated_rubric,
                )
                logger.info("Đã sinh và lưu Barem mới thành công cho question_id=%s", request.question_id)
            except Exception as e:
                logger.warning("Fallback RAG Rubric generation failed: %s. Using default checkpoints.", e)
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

        # 3. Khởi tạo Evaluator Engine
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

        # Gắn cờ cảnh báo và LessonContext vào kết quả trả về
        grading_result.is_auto_generated_rubric = is_auto_generated
        grading_result.warning_message = warning_msg
        grading_result.lesson_context = request.lesson_context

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


# ==========================================
# 4. STUDENT ESSAY OCR EXTRACTION ENDPOINT
# ==========================================


class StudentOcrRequest(APIModel):
    """Request payload to OCR handwritten or captured student answer image."""

    image_url: str | None = Field(default=None, description="Public/S3 URL of the student solution image")
    image_base64: str | None = Field(default=None, description="Base64 data of image (e.g. data:image/png;base64,...)")
    question_id: str | None = Field(default=None, description="Optional question ID for tracking")


class StudentOcrResponse(APIModel):
    """Response containing extracted student text/LaTeX and structured steps."""

    status: Literal["success", "error"] = "success"
    raw_text: str = Field(description="Full text / LaTeX content extracted from image")
    latex_content: str | None = Field(default=None, description="Cleaned LaTeX content if math formulas detected")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    student_steps: list[ExtractedStudentStep] = Field(default_factory=list, description="Extracted line-by-line steps ready for grading")


@router.post(
    "/ocr-student-answer",
    response_model=StudentOcrResponse,
    status_code=status.HTTP_200_OK,
    summary="OCR and segment a student handwritten answer image into steps",
)
async def ocr_student_answer(
    request: StudentOcrRequest,
) -> StudentOcrResponse:
    """Extract handwritten math solution from an image URL or base64 string.
    
    Translates handwritten steps into structured ExtractedStudentStep models
    ready to be passed into /evaluate-single-question.
    """
    import base64
    import httpx
    from app.clients.mathpix_client import MathpixClient

    if not request.image_url and not request.image_base64:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Either image_url or image_base64 must be provided.",
        )

    settings = get_settings()
    image_bytes = b""

    try:
        if request.image_base64:
            base64_data = request.image_base64
            if "," in base64_data:
                base64_data = base64_data.split(",", 1)[1]
            image_bytes = base64.b64decode(base64_data)
        elif request.image_url:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(request.image_url)
                resp.raise_for_status()
                image_bytes = resp.content
    except Exception as e:
        logger.exception("Failed to load image for OCR: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unable to read image: {str(e)}",
        ) from e

    # Gọi Mathpix OCR client nếu đã cấu hình key, hoặc LLM Vision fallback
    raw_text = ""
    steps: list[ExtractedStudentStep] = []
    confidence = 0.95

    try:
        mathpix = MathpixClient(settings=settings)
        # Process image using Mathpix
        result = await mathpix.process_image(image_bytes)
        raw_text = result.text or result.latex or ""
        
        # Segment into lines
        lines = [line.strip() for line in raw_text.split("\n") if line.strip()]
        for idx, line in enumerate(lines):
            steps.append(
                ExtractedStudentStep(
                    step_index=idx + 1,
                    raw_text=line,
                    latex_content=line if "$" in line else None,
                    confidence=result.confidence or 0.95,
                )
            )
    except Exception as e:
        logger.warning("Mathpix OCR unavailable (%s). Falling back to basic step segmentation.", e)
        # Fallback text if OCR credentials not provided in dev
        raw_text = "Học sinh nộp bài bằng ảnh. (Chờ OCR xử lý)"
        steps = [
            ExtractedStudentStep(
                step_index=1,
                raw_text=raw_text,
                confidence=0.8,
            )
        ]

    return StudentOcrResponse(
        status="success",
        raw_text=raw_text,
        latex_content=raw_text if "$" in raw_text else None,
        confidence=confidence,
        student_steps=steps,
    )

