"""API routes for on-demand Teacher-Assisted Essay Grading (Single-Question Co-Pilot)."""

import json
import logging
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import AliasChoices, Field, field_validator

from app.clients.openai_client import OpenAIClient
from app.core.config import get_settings
from app.pipelines.essay_grading_pipeline import EssayGradingInput
from app.schemas.chunk import DistilledRubric, SolutionMethod
from app.schemas.common import APIModel
from app.schemas.essay_grading import (
    EssayGradingResult,
    ExtractedStudentStep,
    LessonContext,
)
from app.services.essay_grading.retrieval_service import HybridRetrievalService
from app.services.essay_grading.rubric_generator import (
    GeneratedRubricResult,
    LLMRubricSynthesisOutput,
    RubricGeneratorService,
)

logger = logging.getLogger(__name__)

router = APIRouter()


class GenerateRubricRequest(APIModel):
    """Payload sent by C# Backend when Teacher clicks 'Tự động tạo Barem bằng AI' cho 1 câu."""

    question_id: str = Field(
        default="custom_q",
        validation_alias=AliasChoices("question_id", "questionId", "id", "question_code"),
        description="ID of the essay question in C# Backend",
    )
    raw_problem: str = Field(
        ...,
        validation_alias=AliasChoices("raw_problem", "rawProblem", "question_content", "questionContent", "content", "problem_text"),
        description="The problem text and LaTeX formulation",
    )
    subject: str = Field(
        default="Toán",
        validation_alias=AliasChoices("subject", "subject_name", "subjectName"),
        description="Môn học",
    )
    grade: int = Field(
        default=10,
        ge=1,
        le=12,
        validation_alias=AliasChoices("grade", "grade_level", "gradeLevel", "grade_number"),
        description="Khối lớp",
    )
    topic: str | None = Field(
        default=None,
        validation_alias=AliasChoices("topic", "chapter_title", "chapterTitle", "chapter"),
        description="Tên chương hoặc chủ đề bài toán",
    )
    lesson_context: LessonContext | None = Field(
        default=None,
        validation_alias=AliasChoices("lesson_context", "lessonContext", "session_info", "sessionInfo"),
        description="Thông tin buổi học từ bảng Lessons",
    )
    teacher_feedback: str | None = Field(
        default=None,
        validation_alias=AliasChoices("teacher_feedback", "teacherFeedback", "feedback"),
        description="Ý kiến góp ý / yêu cầu điều chỉnh của giáo viên khi tạo lại barem",
    )
    current_rubric: Any | None = Field(
        default=None,
        validation_alias=AliasChoices("current_rubric", "currentRubric", "rubric"),
        description="Barem hiện tại cần điều chỉnh",
    )
    max_score: float = Field(
        default=1.0,
        ge=0.0,
        validation_alias=AliasChoices("max_score", "maxScore", "max_possible_score", "maxPossibleScore"),
        description="Điểm tối đa của câu hỏi",
    )


class BatchGenerateRubricsRequest(APIModel):
    """Payload sent by C# Backend when Teacher clicks 'Tự động tạo Barem cho TOÀN BỘ ĐỀ THI'."""

    assignment_id: str | None = Field(
        default="",
        validation_alias=AliasChoices("assignment_id", "assignmentId", "job_id", "jobId", "batch_job_id", "batchJobId"),
        description="ID of the assignment or import job",
    )
    job_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("job_id", "jobId", "batch_job_id", "batchJobId"),
        description="Alias for import job ID",
    )
    questions: list[GenerateRubricRequest] = Field(
        ..., min_length=1, description="List of essay questions to generate rubrics for"
    )
    lesson_context: LessonContext | None = Field(
        default=None,
        validation_alias=AliasChoices("lesson_context", "lessonContext", "session_info", "sessionInfo"),
        description="Thông tin buổi học áp dụng chung cho cả đề thi",
    )


class BatchGenerateRubricsResponse(APIModel):
    """Response containing generated rubrics for all requested questions in the assignment."""

    status: Literal["success", "error"] = "success"
    assignment_id: str = ""
    job_id: str = ""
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
            teacher_feedback=request.teacher_feedback,
            current_rubric=request.current_rubric,
            max_score=request.max_score,
        )
    except Exception as e:
        logger.exception(
            "Error generating rubric for question_id=%s: %s", request.question_id, e
        )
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

        batch_items = [
            {
                "raw_problem": q.raw_problem,
                "question_id": q.question_id,
                "subject": q.subject,
                "grade": q.grade,
                "topic": q.topic,
                "lesson_context": q.lesson_context or request.lesson_context,
                "max_score": q.max_score,
            }
            for q in request.questions
        ]
        generated_rubrics = await generator.generate_rubrics_batch(batch_items)

        effective_id = request.assignment_id or request.job_id or ""
        return BatchGenerateRubricsResponse(
            status="success",
            assignment_id=effective_id,
            job_id=effective_id,
            total_generated=len(generated_rubrics),
            rubrics=generated_rubrics,
        )
    except Exception as e:
        logger.exception(
            "Error in batch rubric generation for assignment_id=%s: %s",
            request.assignment_id,
            e,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Batch rubric generation failed: {str(e)}",
        ) from e





class IngestOfficialRubricRequest(APIModel):
    """Payload sent by C# Backend when Teacher/Admin approves & saves a rubric as Official (is_official=True)."""

    question_id: str = Field(
        ...,
        validation_alias=AliasChoices("question_id", "questionId", "id"),
        description="ID duy nhất của câu hỏi/bài toán trong hệ thống C# Backend",
    )
    raw_problem: str = Field(
        ...,
        validation_alias=AliasChoices("raw_problem", "rawProblem", "question_content", "questionContent", "content", "problem_text"),
        description="Đề bài gốc (bao gồm công thức LaTeX Markdown)",
    )
    official_solution: str = Field(
        default="",
        validation_alias=AliasChoices("official_solution", "officialSolution", "solution_text", "solutionText"),
        description="Lời giải chi tiết ban đầu để đối chiếu",
    )
    subject: str | None = Field(
        default=None,
        validation_alias=AliasChoices("subject", "subject_name", "subjectName"),
        description="Môn học",
    )
    grade: int | None = Field(
        default=None,
        validation_alias=AliasChoices("grade", "grade_level", "gradeLevel"),
        description="Khối lớp",
    )
    topic: str = Field(
        default="Tổng hợp",
        validation_alias=AliasChoices("topic", "chapter_title", "chapterTitle", "chapter"),
        description="Chuyên đề/Chương",
    )
    sub_topic: str | None = Field(
        default=None,
        validation_alias=AliasChoices("sub_topic", "subTopic", "lesson_title", "lessonTitle"),
        description="Tên bài học / Dạng bài chi tiết",
    )
    is_official: bool = Field(
        default=True,
        validation_alias=AliasChoices("is_official", "isOfficial"),
        description="Xác nhận barem chuẩn chính thức",
    )
    # Backend gửi DistilledRubric (camelCase + methods[]), không phải LLMRubricSynthesisOutput (checkpoints phẳng).
    rubric: DistilledRubric = Field(
        ...,
        validation_alias=AliasChoices("rubric", "rubric_data", "rubricData", "generated_rubric"),
        description="Cấu trúc barem đầy đủ (core_concept, final_answer, strategy_steps, methods)",
    )

    @field_validator("official_solution", mode="before")
    @classmethod
    def coerce_null_official_solution(cls, value: Any) -> Any:
        """C# PostAsJsonAsync gửi null; Pydantic không áp default khi key có mặt với null."""
        return "" if value is None else value

    @field_validator("topic", mode="before")
    @classmethod
    def coerce_null_topic(cls, value: Any) -> Any:
        if value is None or (isinstance(value, str) and not value.strip()):
            return "Tổng hợp"
        return value

    @field_validator("rubric", mode="before")
    @classmethod
    def coerce_rubric_payload(cls, value: Any) -> Any:
        """Allow rubric payload to accept solution_method or raw checkpoints if methods is empty."""
        if isinstance(value, str):
            try:
                import json

                value = json.loads(value)
            except Exception:
                pass
        if isinstance(value, dict):
            methods = value.get("methods") or []
            sol_method = value.get("solution_method") or value.get("solutionMethod")
            root_checkpoints = value.get("checkpoints") or value.get("steps") or []
            if not methods:
                if sol_method:
                    value["methods"] = [sol_method]
                elif root_checkpoints:
                    value["methods"] = [{
                        "method_id": "M01",
                        "method_name": "Cách giải chính",
                        "is_primary": True,
                        "checkpoints": root_checkpoints
                    }]
            # Remap 'steps' -> 'checkpoints' inside each method (Frontend sends 'steps')
            # Also normalize field names inside each checkpoint:
            #   stepNumber  -> stepOrder
            #   description / criteria -> name
            #   solutionKey -> expectedOutcome
            def _normalize_checkpoint(cp: dict) -> dict:
                if not isinstance(cp, dict):
                    return cp
                result = dict(cp)
                if "stepOrder" not in result and "stepNumber" in result:
                    result["stepOrder"] = result.pop("stepNumber")
                if not result.get("name"):
                    result["name"] = result.get("description") or result.get("criteria") or ""
                if not result.get("expectedOutcome") and not result.get("expected_outcome"):
                    result["expectedOutcome"] = result.get("solutionKey") or result.get("solution_key") or ""
                return result

            normalized_methods = []
            for m in value.get("methods") or []:
                if isinstance(m, dict):
                    if "steps" in m and "checkpoints" not in m:
                        m = {**m, "checkpoints": m.pop("steps")}
                    m["checkpoints"] = [_normalize_checkpoint(cp) for cp in (m.get("checkpoints") or [])]
                normalized_methods.append(m)
            value["methods"] = normalized_methods
        return value



class IngestOfficialRubricResponse(APIModel):
    """Response DTO when official rubric ingestion completes."""

    status: Literal["success", "ignored", "error"] = "success"
    question_id: str
    is_official: bool
    inserted_chunks: int = 0
    message: str = ""


@router.post(
    "/ingest-official-rubric",
    response_model=IngestOfficialRubricResponse,
    status_code=status.HTTP_200_OK,
    summary="Ingest and index an Official Verified Rubric into pgvector Knowledge Base",
)
async def ingest_official_rubric(
    request: IngestOfficialRubricRequest,
) -> IngestOfficialRubricResponse:
    """Endpoint called when Backend confirms a Rubric is Official (is_official=True).

    Only official rubrics are chunked & embedded into pgvector database.
    If is_official=False, the ingestion request is safely ignored to prevent knowledge base pollution.
    """
    if not request.is_official:
        logger.info("Skipping knowledge ingestion for question_id=%s because is_official=False", request.question_id)
        return IngestOfficialRubricResponse(
            status="ignored",
            question_id=request.question_id,
            is_official=False,
            inserted_chunks=0,
            message="Rubric is not official (is_official=false). Knowledge base unchanged.",
        )

    try:
        from app.schemas.chunk import (
            DistilledRubric,
            DistilledRubricDocument,
            RawData,
            RubricMetadata,
            SearchContext,
        )
        from app.services.essay_grading.knowledge_base_service import KnowledgeBaseService

        from app.retrieval.taxonomy_resolver import MathTaxonomyResolver
        from app.services.essay_grading.retrieval_service import HybridRetrievalService

        settings = get_settings()
        effective_subject = request.subject or "Toán"
        effective_grade = request.grade or 10

        effective_topic = request.topic
        effective_sub_topic = request.sub_topic
        effective_difficulty = None
        inherited_strategy_steps = list(request.rubric.strategy_steps or [])
        inherited_common_pitfalls = list(request.rubric.common_pitfalls or [])

        # 1. Tham khảo RAG retrieval từ Knowledge Base (Vector Search) để kế thừa toàn bộ tri thức
        try:
            retrieval_service = HybridRetrievalService(settings=settings)
            rag_matches = await retrieval_service.retrieve_reference_rubrics(
                query_text=request.raw_problem,
                subject=effective_subject,
                grade=effective_grade,
                top_k=3,
            )
            if rag_matches and rag_matches[0].payload:
                best_payload = rag_matches[0].payload
                match_score = rag_matches[0].final_score

                # Kế thừa topic nếu hiện tại bị thiếu hoặc "Tổng hợp"
                if not effective_topic or effective_topic.strip() in ("", "Tổng hợp", "Chưa xác định", "General", "Khác"):
                    if best_payload.topic and best_payload.topic.strip() not in ("", "Tổng hợp", "Chưa xác định", "General", "Khác"):
                        effective_topic = best_payload.topic.strip()
                        logger.info("Dynamic RAG inheritance -> topic: '%s' (score=%.4f)", effective_topic, match_score)

                # Kế thừa sub_topic nếu thiếu
                if not effective_sub_topic and best_payload.sub_topic:
                    effective_sub_topic = best_payload.sub_topic.strip()
                    logger.info("Dynamic RAG inheritance -> sub_topic: '%s'", effective_sub_topic)

                # Kế thừa difficulty_level nếu có
                if best_payload.difficulty_level:
                    effective_difficulty = best_payload.difficulty_level

                # Kế thừa/Bổ sung strategy_steps nếu bị trống
                if not inherited_strategy_steps and best_payload.strategy_steps:
                    inherited_strategy_steps = list(best_payload.strategy_steps)
                    logger.info("Dynamic RAG inheritance -> %d strategy_steps", len(inherited_strategy_steps))

                # Kế thừa/Bổ sung common_pitfalls nếu bị trống
                if not inherited_common_pitfalls and best_payload.common_pitfalls:
                    inherited_common_pitfalls = list(best_payload.common_pitfalls)
                    logger.info("Dynamic RAG inheritance -> %d common_pitfalls", len(inherited_common_pitfalls))

        except Exception as rag_err:
            logger.warning("RAG dynamic inheritance lookup failed, falling back: %s", rag_err)

        # 2. Fallback sang Taxonomy Resolver nếu RAG chưa có dữ liệu tương tự
        if not effective_topic or effective_topic.strip() in ("", "Tổng hợp", "Chưa xác định", "General", "Khác"):
            resolver = MathTaxonomyResolver()
            effective_topic = resolver.deduce_topic(
                raw_problem=request.raw_problem,
                grade=effective_grade,
                current_topic=request.topic,
            )

        keywords = [effective_subject, f"Lớp {effective_grade}", effective_topic]
        if effective_sub_topic:
            keywords.append(effective_sub_topic)

        rubric_methods = getattr(request.rubric, "methods", None)
        if not rubric_methods:
            sol_m = getattr(request.rubric, "solution_method", None)
            if sol_m:
                rubric_methods = [sol_m]
            else:
                method_name = getattr(request.rubric, "method_name", None) or "Phương pháp chuẩn SGK"
                checkpoints = getattr(request.rubric, "checkpoints", [])
                rubric_methods = [
                    SolutionMethod(
                        method_id="M01",
                        method_name=method_name,
                        is_primary=True,
                        checkpoints=checkpoints,
                    )
                ]

        doc = DistilledRubricDocument(
            id=request.question_id,
            metadata=RubricMetadata(
                subject=effective_subject,
                grade=effective_grade,
                topic=effective_topic,
                sub_topic=effective_sub_topic,
                difficulty_level=effective_difficulty or "Thông hiểu",
                source_provider="TeacherOfficial",
                source_quality_rank=1,
            ),
            search_context=SearchContext(
                keywords=keywords,
                embedding_text=f"{request.raw_problem}\nConcept: {request.rubric.core_concept}",
            ),
            raw_data=RawData(
                raw_problem=request.raw_problem,
                official_solution=request.official_solution or request.rubric.final_answer,
            ),
            distilled_rubric=DistilledRubric(
                core_concept=request.rubric.core_concept,
                final_answer=request.rubric.final_answer,
                strategy_steps=inherited_strategy_steps,
                methods=rubric_methods,
                common_pitfalls=inherited_common_pitfalls,
            ),
        )

        settings = get_settings()
        kb_service = KnowledgeBaseService(settings=settings)
        inserted_count = await kb_service.ingest_official_rubric(doc)

        return IngestOfficialRubricResponse(
            status="success",
            question_id=request.question_id,
            is_official=True,
            inserted_chunks=inserted_count,
            message=f"Successfully indexed {inserted_count} chunks into pgvector knowledge base.",
        )
    except Exception as e:
        logger.exception("Error ingesting official rubric for question_id=%s: %s", request.question_id, e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Official rubric ingestion failed: {str(e)}",
        ) from e


# ==========================================
# 2. SINGLE-QUESTION ESSAY GRADING ON-DEMAND
# ==========================================


class SingleQuestionGradingRequest(APIModel):
    """Payload sent by C# Backend when Teacher clicks 'AI Chấm Hộ' for a single question."""

    submission_id: str = Field(
        ...,
        validation_alias=AliasChoices("submission_id", "submissionId", "attempt_id", "attemptId"),
        description="ID of the student's submission",
    )
    question_id: str = Field(
        ...,
        validation_alias=AliasChoices("question_id", "questionId", "id"),
        description="ID of the specific essay question",
    )
    raw_problem: str = Field(
        ...,
        validation_alias=AliasChoices("raw_problem", "rawProblem", "question_content", "questionContent", "content"),
        description="The problem text and LaTeX formulation",
    )
    max_score: float = Field(
        default=1.0,
        gt=0.0,
        validation_alias=AliasChoices("max_score", "maxScore", "max_possible_score", "maxPossibleScore", "points"),
        description="Max score configured by teacher for this question",
    )

    # Input format: either direct text/steps or raw answer text
    student_answer_text: str | None = Field(
        default=None,
        validation_alias=AliasChoices("student_answer_text", "studentAnswerText", "answer_text", "answerText", "solution_text"),
        description="Raw or OCR text/LaTeX of the student's solution",
    )
    student_steps: list[ExtractedStudentStep] | None = Field(
        default=None,
        validation_alias=AliasChoices("student_steps", "studentSteps", "steps"),
        description="Pre-segmented student steps (if available from frontend or OCR)",
    )

    @field_validator("student_steps", mode="before")
    @classmethod
    def coerce_student_steps(cls, value: Any) -> Any:
        """Coerce raw strings or C# StudentStepDto dicts into ExtractedStudentStep dicts."""
        if not value or not isinstance(value, list):
            return value
        coerced = []
        for idx, item in enumerate(value):
            if isinstance(item, str):
                coerced.append({
                    "step_index": idx + 1,
                    "raw_text": item,
                    "latex_content": item if "$" in item else None,
                    "confidence": 1.0,
                })
            elif isinstance(item, dict):
                step_idx = item.get("step_index") or item.get("stepIndex") or item.get("stepNumber") or (idx + 1)
                raw_txt = item.get("raw_text") or item.get("rawText") or item.get("text") or ""
                latex_cnt = item.get("latex_content") or item.get("latexContent") or item.get("formulaLatex") or item.get("formula_latex")
                coerced.append({
                    "step_index": step_idx,
                    "raw_text": raw_txt,
                    "latex_content": latex_cnt,
                    "confidence": item.get("confidence", 1.0),
                })
            else:
                coerced.append(item)
        return coerced

    # Reference / Barem context (Optional: if C# backend passes teacher's custom rubric checkpoints)
    reference_method: SolutionMethod | None = Field(
        default=None,
        validation_alias=AliasChoices("reference_method", "referenceMethod", "rubric", "Rubric", "solution_method"),
        description="Specific solution method & rubric checkpoints to grade against",
    )

    @field_validator("reference_method", mode="before")
    @classmethod
    def coerce_reference_method(cls, value: Any) -> Any:
        """Coerce dictionary with checkpoints into SolutionMethod object."""
        if not value or not isinstance(value, dict):
            return value

        # If it's already a valid SolutionMethod dict
        if "method_id" in value and "checkpoints" in value:
            return value

        # If passed from Backend as { checkpoints: [...] }
        raw_cps = value.get("checkpoints") or value.get("Steps") or value.get("steps") or []
        checkpoints = []
        for idx, cp in enumerate(raw_cps):
            if isinstance(cp, dict):
                step_ord = cp.get("step_order") or cp.get("stepOrder") or cp.get("stepNumber") or cp.get("step_number") or (idx + 1)
                cp_name = cp.get("name") or cp.get("description") or cp.get("Description") or f"Bước {step_ord}"
                exp_outcome = cp.get("expected_outcome") or cp.get("expectedOutcome") or cp.get("solutionKey") or cp.get("SolutionKey") or cp_name
                checkpoints.append({
                    "step_order": step_ord,
                    "name": cp_name,
                    "expected_outcome": exp_outcome,
                    "is_mandatory": cp.get("is_mandatory", True),
                })

        return {
            "method_id": value.get("method_id", "M01"),
            "method_name": value.get("method_name", "Phương pháp chuẩn"),
            "checkpoints": checkpoints,
        }

    lesson_context: LessonContext | None = Field(
        default=None,
        validation_alias=AliasChoices("lesson_context", "lessonContext", "session_info", "sessionInfo"),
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

    Delegates end-to-end multi-tier evaluation to EssayGradingPipeline.
    """
    try:
        # 1. Chuẩn bị danh sách student_steps từ input
        extracted_steps: list[ExtractedStudentStep] = []
        if request.student_steps:
            extracted_steps = request.student_steps
        elif request.student_answer_text:
            lines = [
                line.strip()
                for line in request.student_answer_text.split("\n")
                if line.strip()
            ]
            for idx, line in enumerate(lines):
                extracted_steps.append(
                    ExtractedStudentStep(
                        step_index=idx + 1,
                        raw_text=line,
                        latex_content=line if "$" in line else None,
                        confidence=1.0,
                    )
                )
        if not extracted_steps:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Nội dung bài làm của học sinh đang bị trống (chưa có chữ hoặc chưa trích xuất OCR). Vui lòng kiểm tra lại bài nộp trước khi chấm bằng AI.",
            )

        # 2. Khởi tạo & gọi EssayGradingPipeline
        from app.workers.composition import build_essay_grading_pipeline

        settings = get_settings()
        pipeline = build_essay_grading_pipeline(settings=settings)

        grading_input = EssayGradingInput(
            submission_id=request.submission_id,
            question_id=request.question_id,
            raw_problem=request.raw_problem,
            student_steps=extracted_steps,
            max_possible_score=request.max_score,
            reference_method=request.reference_method,
            lesson_context=request.lesson_context,
            subject=request.lesson_context.subject
            if request.lesson_context
            else "Toán",
            grade=request.lesson_context.grade if request.lesson_context else 10,
            topic=request.lesson_context.lesson_title
            if request.lesson_context
            else None,
        )

        grading_result: EssayGradingResult = await pipeline.grade_single_question(
            grading_input
        )

        logger.info(
            "Completed single question grading for submission_id=%s, question_id=%s:\nScore: %.2f/%.2f | Risk: %s\nResult Output:\n%s",
            request.submission_id,
            request.question_id,
            grading_result.suggested_score,
            grading_result.max_possible_score,
            grading_result.review_status.value,
            json.dumps(grading_result.model_dump(mode="json"), ensure_ascii=False, indent=2),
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
        logger.exception(
            "Error evaluating single question submission_id=%s question_id=%s",
            request.submission_id,
            request.question_id,
        )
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
    via EssayGradingPipeline.grade_submission_batch.
    """
    try:
        from app.workers.composition import build_essay_grading_pipeline

        settings = get_settings()
        pipeline = build_essay_grading_pipeline(settings=settings)

        grading_inputs: list[EssayGradingInput] = []
        for q_req in request.questions:
            extracted_steps: list[ExtractedStudentStep] = []
            if q_req.student_steps:
                extracted_steps = q_req.student_steps
            elif q_req.student_answer_text:
                lines = [
                    line.strip()
                    for line in q_req.student_answer_text.split("\n")
                    if line.strip()
                ]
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

            grading_inputs.append(
                EssayGradingInput(
                    submission_id=request.submission_id,
                    question_id=q_req.question_id,
                    raw_problem=q_req.raw_problem,
                    student_steps=extracted_steps,
                    max_possible_score=q_req.max_score,
                    reference_method=q_req.reference_method,
                    lesson_context=q_req.lesson_context,
                    subject=q_req.lesson_context.subject
                    if q_req.lesson_context
                    else "Toán",
                    grade=q_req.lesson_context.grade if q_req.lesson_context else 10,
                    topic=q_req.lesson_context.lesson_title
                    if q_req.lesson_context
                    else None,
                )
            )

        results = await pipeline.grade_submission_batch(grading_inputs)

        return SubmissionBatchGradingResponse(
            status="success",
            submission_id=request.submission_id,
            total_questions=len(results),
            results=list(results),
        )
    except Exception as e:
        logger.exception(
            "Error in batch grading submission_id=%s", request.submission_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Batch Essay Grading failed: {str(e)}",
        ) from e


# ==========================================
# 4. STUDENT ESSAY OCR EXTRACTION ENDPOINT
# ==========================================


class StudentOcrRequest(APIModel):
    """Request payload to OCR handwritten or captured student answer image."""

    image_url: str | None = Field(
        default=None, description="Public/S3 URL of the student solution image"
    )
    image_base64: str | None = Field(
        default=None,
        description="Base64 data of image (e.g. data:image/png;base64,...)",
    )
    question_id: str | None = Field(
        default=None, description="Optional question ID for tracking"
    )


class StudentOcrResponse(APIModel):
    """Response containing extracted student text/LaTeX and structured steps."""

    status: Literal["success", "error"] = "success"
    raw_text: str = Field(description="Full text / LaTeX content extracted from image")
    latex_content: str | None = Field(
        default=None, description="Cleaned LaTeX content if math formulas detected"
    )
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    student_steps: list[ExtractedStudentStep] = Field(
        default_factory=list,
        description="Extracted line-by-line steps ready for grading",
    )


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
        logger.warning(
            "Mathpix OCR unavailable (%s). Falling back to basic step segmentation.", e
        )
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
