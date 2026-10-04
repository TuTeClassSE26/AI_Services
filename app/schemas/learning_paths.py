"""Learning path generation job and result contracts."""

from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import APIModel
from app.schemas.jobs import BaseJobMessage, JobType


class LearningPathGenerationJob(BaseJobMessage):
    """Queue command specifying learner and learning-path context."""

    job_type: Literal[JobType.LEARNING_PATH_GENERATE] = JobType.LEARNING_PATH_GENERATE
    student_id: UUID
    class_id: UUID
    goal: str = Field(min_length=1)


class LearningPathStep(APIModel):
    """One ordered activity in a proposed learning path."""

    title: str
    description: str
    order: int = Field(ge=1)


class LearningPath(APIModel):
    """Proposed sequence of activities for a learner."""

    student_id: UUID
    steps: list[LearningPathStep] = Field(default_factory=list)
