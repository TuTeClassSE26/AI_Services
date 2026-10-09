"""Handler for student analysis jobs."""

from app.pipelines.student_analysis_pipeline import StudentAnalysisPipeline
from app.schemas.students import StudentAnalysisJob


class StudentAnalysisHandler:
    """Delegate student-analysis commands to the injected pipeline."""

    def __init__(self, pipeline: StudentAnalysisPipeline) -> None:
        self._pipeline = pipeline

    async def handle(self, job: StudentAnalysisJob) -> None:
        """Run the injected pipeline; propagate failures to the consumer."""
        await self._pipeline.run(job)
