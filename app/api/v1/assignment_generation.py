"""Local preview for assignment generation. Production jobs arrive on RabbitMQ."""

from fastapi import APIRouter, HTTPException

from app.core.config import Settings, get_settings
from app.schemas.assignment_generation import AssignmentGenerationResult, TeacherRequest
from app.services.assignment_generation.blueprint import BlueprintError
from app.workers.composition import build_assignment_generation_pipeline

router = APIRouter()


@router.post("/preview", response_model=AssignmentGenerationResult)
async def preview_assignment(
    request: TeacherRequest,
) -> AssignmentGenerationResult:
    """Run the same pipeline the worker uses and return the verified questions."""
    settings: Settings = get_settings()
    pipeline = build_assignment_generation_pipeline(settings)
    try:
        return await pipeline.run(request)
    except BlueprintError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
