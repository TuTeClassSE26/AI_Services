"""Student analysis job and result contracts."""

from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import APIModel
from app.schemas.jobs import BaseJobMessage, JobType


class StudentAnalysisJob(BaseJobMessage):
    """Queue command identifying student data to analyze."""

    job_type: Literal[JobType.STUDENT_ANALYZE] = JobType.STUDENT_ANALYZE
    student_id: UUID
    class_id: UUID


class StudentAnalysisResult(APIModel):
    """Proposed student insights returned for Backend review."""

    student_id: UUID
    strengths: list[str] = Field(default_factory=list)
    improvement_areas: list[str] = Field(default_factory=list)
    summary: str
