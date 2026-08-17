"""Student analysis pipeline skeleton."""

from app.chains.student_analysis_chain import StudentAnalysisChain
from app.clients.backend_client import BackendClient
from app.schemas.students import StudentAnalysisJob, StudentAnalysisResult


class StudentAnalysisPipeline:
    """Coordinate backend context retrieval and student analysis."""

    def __init__(
        self,
        backend_client: BackendClient,
        analysis_chain: StudentAnalysisChain,
    ) -> None:
        self._backend_client = backend_client
        self._analysis_chain = analysis_chain

    async def run(self, job: StudentAnalysisJob) -> StudentAnalysisResult:
        """Analyze student learning data in a future implementation milestone."""
        del job
        raise NotImplementedError("Student analysis pipeline is not implemented")
