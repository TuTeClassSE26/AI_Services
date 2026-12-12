"""Top-level router for API version 1."""

from fastapi import APIRouter

from app.api.v1 import (
    ai_logs,
    analysis,
    assignment_generation,
    chat,
    content_processing,
    essay_grading,
    health,
    learning_paths,
    question_tagging,
    student_assessment,
    student_assessment_debug,
)

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(ai_logs.router, prefix="/ai-logs", tags=["ai-logs"])
api_router.include_router(chat.router, prefix="/chat", tags=["chat"])
api_router.include_router(analysis.router, prefix="/analysis", tags=["analysis"])
api_router.include_router(
    essay_grading.router,
    prefix="/essay-grading",
    tags=["essay-grading"],
)
api_router.include_router(
    essay_grading.router,
    prefix="/essay_grading",
    tags=["essay-grading"],
)
api_router.include_router(
    content_processing.router,
    prefix="/content-processing",
    tags=["content-processing"],
)
api_router.include_router(
    assignment_generation.router,
    prefix="/assignment-generation",
    tags=["assignment-generation"],
)
api_router.include_router(
    question_tagging.router,
    prefix="/question-tagging",
    tags=["question-tagging"],
)
api_router.include_router(
    learning_paths.router,
    prefix="/learning-paths",
    tags=["learning-paths"],
)
api_router.include_router(
    student_assessment.router,
    prefix="/student-assessment",
    tags=["student-assessment"],
)
api_router.include_router(
    student_assessment_debug.router,
    prefix="/student-assessment/debug",
    tags=["student-assessment-debug"],
)
api_router.include_router(
    content_processing.router,
    prefix="/content_processing",
    tags=["content-processing"],
)
