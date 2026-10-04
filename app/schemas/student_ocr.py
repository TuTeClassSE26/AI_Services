"""Provider-neutral student answer OCR extraction contract."""

from app.schemas.common import APIModel
from app.schemas.essay_grading import ExtractedStudentStep


class StudentOcrExtraction(APIModel):
    """Provider-neutral extracted text, confidence and student steps."""

    status: str = "success"
    raw_text: str
    latex_content: str | None
    confidence: float
    student_steps: list[ExtractedStudentStep]
