"""Orchestrate essay HTTP use cases with injected grading and retrieval dependencies."""

import logging

from app.core.exceptions import JobValidationError
from app.pipelines.essay_grading_pipeline import EssayGradingInput, EssayGradingPipeline
from app.schemas.chunk import SolutionMethod
from app.schemas.essay_grading import EssayGradingResult, ExtractedStudentStep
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
from app.services.essay_grading.knowledge_base_service import KnowledgeBaseService
from app.services.essay_grading.retrieval_service import HybridRetrievalService
from app.services.essay_grading.rubric_generator import (
    GeneratedRubricResult,
    RubricGeneratorService,
)

logger = logging.getLogger(__name__)


async def generate_rubric(
    request: GenerateRubricRequest,
    generator: RubricGeneratorService,
) -> GeneratedRubricResult:
    """Endpoint called when Teacher/Backend creates an essay question and requests AI-generated Rubric."""
    return await generator.generate_rubric_for_question(
        raw_problem=request.raw_problem,
        question_id=request.question_id,
        subject=request.subject,
        grade=request.grade,
        topic=request.topic,
        lesson_context=request.lesson_context,
        teacher_feedback=request.teacher_feedback,
        current_rubric=request.current_rubric,
        raw_solution=request.raw_solution or request.existing_solution_key,
        max_score=request.max_score,
        owner_teacher_id=request.owner_teacher_id,
        total_score=request.total_score,
    )


async def generate_rubrics_batch(
    request: BatchGenerateRubricsRequest,
    generator: RubricGeneratorService,
) -> BatchGenerateRubricsResponse:
    """Endpoint called when Teacher clicks 'Tạo barem cho toàn bộ đề thi'."""
    batch_items = [
        {
            "raw_problem": q.raw_problem,
            "question_id": q.question_id,
            "subject": q.subject,
            "grade": q.grade,
            "topic": q.topic,
            "lesson_context": q.lesson_context or request.lesson_context,
            "teacher_feedback": q.teacher_feedback,
            "current_rubric": q.current_rubric,
            "raw_solution": q.raw_solution or q.existing_solution_key,
            "max_score": q.max_score,
            "owner_teacher_id": q.owner_teacher_id or request.owner_teacher_id,
            "total_score": q.total_score or request.total_score,
        }
        for q in request.questions
    ]
    generated_rubrics = await generator.generate_rubrics_batch(batch_items)

    return BatchGenerateRubricsResponse(
        status="success",
        assignment_id=request.assignment_id or "",
        job_id=request.job_id or "",
        total_generated=len(generated_rubrics),
        rubrics=generated_rubrics,
    )


async def ingest_official_rubric(
    request: IngestOfficialRubricRequest,
    retrieval_service: HybridRetrievalService,
    kb_service: KnowledgeBaseService,
) -> IngestOfficialRubricResponse:
    """Endpoint called when Backend confirms a Rubric is Official (is_official=True).

    Only official rubrics are chunked & embedded into pgvector database.
    If is_official=False, the ingestion request is safely ignored to prevent knowledge base pollution.
    """
    if not request.is_official:
        logger.info(
            "Skipping knowledge ingestion for question_id=%s because is_official=False",
            request.question_id,
        )
        return IngestOfficialRubricResponse(
            status="ignored",
            question_id=request.question_id,
            is_official=False,
            inserted_chunks=0,
            message="Rubric is not official (is_official=false). Knowledge base unchanged.",
        )

    from app.retrieval.taxonomy_resolver import MathTaxonomyResolver
    from app.schemas.chunk import (
        DistilledRubric,
        DistilledRubricDocument,
        RawData,
        RubricMetadata,
        SearchContext,
    )

    effective_subject = request.subject or "Toán"
    effective_grade = request.grade or 10

    # A topic equal to the subject name ("Toán") carries no topic information:
    # treat it as missing so RAG inheritance / taxonomy can resolve the real chapter.
    effective_topic: str | None = request.topic
    if (
        effective_topic
        and effective_topic.strip().casefold() == effective_subject.strip().casefold()
    ):
        effective_topic = None
    effective_sub_topic = request.sub_topic
    effective_difficulty = None
    inherited_strategy_steps = list(request.rubric.strategy_steps or [])
    inherited_common_pitfalls = list(request.rubric.common_pitfalls or [])

    # 1. Tham khảo RAG retrieval từ Knowledge Base (Vector Search) để kế thừa toàn bộ tri thức
    rag_matches = await retrieval_service.retrieve_reference_rubrics(
        query_text=request.raw_problem,
        subject=effective_subject,
        grade=effective_grade,
        top_k=5,
        question_type="essay",
        owner_teacher_id=request.owner_teacher_id,
    )
    if rag_matches and rag_matches[0].payload:
        best_payload = rag_matches[0].payload
        match_score = rag_matches[0].final_score

        # Kế thừa topic nếu hiện tại bị thiếu hoặc "Tổng hợp"
        if not effective_topic or effective_topic.strip() in (
            "",
            "Tổng hợp",
            "Chưa xác định",
            "General",
            "Khác",
        ):
            if best_payload.topic and best_payload.topic.strip() not in (
                "",
                "Tổng hợp",
                "Chưa xác định",
                "General",
                "Khác",
            ):
                effective_topic = best_payload.topic.strip()
                logger.info(
                    "Dynamic RAG inheritance -> topic: '%s' (score=%.4f)",
                    effective_topic,
                    match_score,
                )

        # Kế thừa sub_topic nếu thiếu
        if not effective_sub_topic and best_payload.sub_topic:
            effective_sub_topic = best_payload.sub_topic.strip()
            logger.info(
                "Dynamic RAG inheritance -> sub_topic: '%s'",
                effective_sub_topic,
            )

        # Kế thừa difficulty_level nếu có
        if best_payload.difficulty_level:
            effective_difficulty = best_payload.difficulty_level

        # Kế thừa/Bổ sung strategy_steps nếu bị trống
        if not inherited_strategy_steps and best_payload.strategy_steps:
            inherited_strategy_steps = list(best_payload.strategy_steps)
            logger.info(
                "Dynamic RAG inheritance -> %d strategy_steps",
                len(inherited_strategy_steps),
            )

        # Kế thừa/Bổ sung common_pitfalls nếu bị trống
        if not inherited_common_pitfalls and best_payload.common_pitfalls:
            inherited_common_pitfalls = list(best_payload.common_pitfalls)
            logger.info(
                "Dynamic RAG inheritance -> %d common_pitfalls",
                len(inherited_common_pitfalls),
            )

    # 2. Fallback sang Taxonomy Resolver nếu RAG chưa có dữ liệu tương tự
    if not effective_topic or effective_topic.strip() in (
        "",
        "Tổng hợp",
        "Chưa xác định",
        "General",
        "Khác",
    ):
        resolver = MathTaxonomyResolver()
        effective_topic = resolver.deduce_topic(
            raw_problem=request.raw_problem,
            grade=effective_grade,
            current_topic=effective_topic,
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
            method_name = (
                getattr(request.rubric, "method_name", None) or "Phương pháp chuẩn SGK"
            )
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
            owner_teacher_id=request.owner_teacher_id,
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

    inserted_count = await kb_service.ingest_official_rubric(doc)

    return IngestOfficialRubricResponse(
        status="success",
        question_id=request.question_id,
        is_official=True,
        inserted_chunks=inserted_count,
        message=f"Successfully indexed {inserted_count} chunks into pgvector knowledge base.",
    )


async def evaluate_single_question(
    request: SingleQuestionGradingRequest,
    pipeline: EssayGradingPipeline,
) -> SingleQuestionGradingResponse:
    """Synchronous endpoint called when teacher clicks 'Soi câu này bằng AI'.

    Delegates end-to-end multi-tier evaluation to EssayGradingPipeline.
    """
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
        raise JobValidationError(
            "Nội dung bài làm của học sinh đang bị trống (chưa có chữ hoặc chưa trích xuất OCR). Vui lòng kiểm tra lại bài nộp trước khi chấm bằng AI."
        )

    # 2. Khởi tạo & gọi EssayGradingPipeline

    grading_input = EssayGradingInput(
        submission_id=request.submission_id,
        question_id=request.question_id,
        raw_problem=request.raw_problem,
        student_steps=extracted_steps,
        max_possible_score=request.max_score,
        reference_method=request.reference_method,
        lesson_context=request.lesson_context,
        subject=(request.lesson_context.subject if request.lesson_context else "Toán"),
        grade=request.lesson_context.grade if request.lesson_context else None,
        topic=(request.lesson_context.lesson_title if request.lesson_context else None),
    )

    grading_result: EssayGradingResult = await pipeline.grade_single_question(
        grading_input
    )

    logger.info(
        "Essay grading completed submission_id=%s question_id=%s step_count=%s",
        request.submission_id,
        request.question_id,
        len(grading_result.step_evaluations),
    )

    return SingleQuestionGradingResponse(
        status="success",
        submission_id=request.submission_id,
        question_id=request.question_id,
        result=grading_result,
    )


async def evaluate_submission_questions(
    request: SubmissionBatchGradingRequest,
    pipeline: EssayGradingPipeline,
) -> SubmissionBatchGradingResponse:
    """Synchronous batch endpoint for Action Level 2.

    Runs grading for all essay questions belonging to one student concurrently
    via EssayGradingPipeline.grade_submission_batch.
    """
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
        grading_inputs.append(
            EssayGradingInput(
                submission_id=request.submission_id,
                question_id=q_req.question_id,
                raw_problem=q_req.raw_problem,
                student_steps=extracted_steps,
                max_possible_score=q_req.max_score,
                reference_method=q_req.reference_method,
                lesson_context=q_req.lesson_context,
                subject=(
                    q_req.lesson_context.subject if q_req.lesson_context else "Toán"
                ),
                grade=q_req.lesson_context.grade if q_req.lesson_context else None,
                topic=(
                    q_req.lesson_context.lesson_title if q_req.lesson_context else None
                ),
            )
        )

    results = await pipeline.grade_submission_batch(grading_inputs)

    return SubmissionBatchGradingResponse(
        status="success",
        submission_id=request.submission_id,
        total_questions=len(results),
        results=list(results),
    )
