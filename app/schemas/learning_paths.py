"""Learning path generation job and result contracts."""

from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import APIModel
from app.schemas.jobs import BaseJobMessage, JobType


class LearningPathGenerationJob(BaseJobMessage):
    job_type: Literal[JobType.LEARNING_PATH_GENERATE] = JobType.LEARNING_PATH_GENERATE
    student_id: UUID
    class_id: UUID
    goal: str = Field(min_length=1)


class LearningPathStep(APIModel):
    title: str
    description: str
    order: int = Field(ge=1)


class LearningPath(APIModel):
    student_id: UUID
    steps: list[LearningPathStep] = Field(default_factory=list)
