"""Exercise generation job and result contracts."""

from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import APIModel
from app.schemas.jobs import BaseJobMessage, JobType


class ExerciseDifficulty(StrEnum):
    """Difficulty levels available for generated exercises."""

    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class ExerciseGenerationJob(BaseJobMessage):
    """Queue command specifying exercise topic, level, and quantity."""

    job_type: Literal[JobType.EXERCISE_GENERATE] = JobType.EXERCISE_GENERATE
    document_ids: list[UUID] = Field(min_length=1)
    count: int = Field(default=5, ge=1, le=50)
    difficulty: ExerciseDifficulty = ExerciseDifficulty.MEDIUM


class GeneratedExercise(APIModel):
    """Generated question content and its expected answer."""

    question: str
    answer: str
    explanation: str | None = None
