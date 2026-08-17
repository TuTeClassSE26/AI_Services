"""Handler for student analysis jobs."""

from app.pipelines.student_analysis_pipeline import StudentAnalysisPipeline
from app.schemas.students import StudentAnalysisJob


class StudentAnalysisHandler:
    def __init__(self, pipeline: StudentAnalysisPipeline) -> None:
        self._pipeline = pipeline

    async def handle(self, job: StudentAnalysisJob) -> None:
        await self._pipeline.run(job)
