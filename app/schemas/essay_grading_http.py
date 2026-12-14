"""HTTP request and response contracts for essay grading and rubric workflows."""

from typing import Any, Literal
from uuid import UUID

from pydantic import AliasChoices, Field, field_validator, model_validator

from app.schemas.chunk import MAX_COMMON_PITFALLS, SolutionMethod
from app.schemas.common import APIModel
from app.schemas.essay_grading import (
    EssayGradingResult,
    ExtractedStudentStep,
    LessonContext,
)
from app.services.essay_grading.rubric_generator import (
    GeneratedRubricResult,
    LLMRubricSynthesisOutput,
)


def _clean_common_pitfalls(value: Any) -> list[str]:
    """Keep non-empty common student mistakes; tolerate a single string or junk."""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    pitfalls = [str(p).strip() for p in value if isinstance(p, str) and p.strip()]
    return pitfalls[:MAX_COMMON_PITFALLS]


def validate_entity_uuid(value: str) -> str:
    """Validate persisted entity identity while keeping HTTP DTO fields strings."""
    parsed = UUID(value.strip())
    if parsed.int == 0:
        raise ValueError("Empty UUID is not a valid entity identity")
    return str(parsed)


class GenerateRubricRequest(APIModel):
    """Payload sent by C# Backend when Teacher clicks 'Tự động tạo Barem bằng AI' cho 1 câu."""

    question_id: str = Field(
        default="custom_q",
        validation_alias=AliasChoices(
            "question_id", "questionId", "id", "question_code"
        ),
        description="ID of the essay question in C# Backend",
    )

    @field_validator("question_id", mode="before")
    @classmethod
    def _coerce_null_question_id(cls, value: Any) -> str:
        """Accept null or blank question_id from standalone BackEnd calls."""
        if value is None or (isinstance(value, str) and not value.strip()):
            return "custom_q"
        return str(value)

    raw_problem: str = Field(
        ...,
        validation_alias=AliasChoices(
            "raw_problem",
            "rawProblem",
            "question_content",
            "questionContent",
            "content",
            "problem_text",
        ),
        description="The problem text and LaTeX formulation",
    )
    subject: str | None = Field(
        default=None,
        validation_alias=AliasChoices("subject", "subject_name", "subjectName"),
        description="Môn học",
    )
    grade: int | None = Field(
        default=None,
        ge=1,
        le=12,
        validation_alias=AliasChoices(
            "grade", "grade_level", "gradeLevel", "grade_number"
        ),
        description="Khối lớp",
    )
    topic: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "topic", "chapter_title", "chapterTitle", "chapter"
        ),
        description="Tên chương hoặc chủ đề bài toán",
    )
    lesson_context: LessonContext | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "lesson_context", "lessonContext", "session_info", "sessionInfo"
        ),
        description="Thông tin buổi học từ bảng Lessons",
    )
    teacher_feedback: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "teacher_feedback", "teacherFeedback", "feedback"
        ),
        description="Ý kiến góp ý / yêu cầu điều chỉnh của giáo viên khi tạo lại barem",
    )
    current_rubric: Any | None = Field(
        default=None,
        validation_alias=AliasChoices("current_rubric", "currentRubric", "rubric"),
        description="Barem hiện tại cần điều chỉnh",
    )
    raw_solution: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "raw_solution",
            "rawSolution",
            "solution_text",
            "solutionText",
            "official_solution",
            "officialSolution",
        ),
        description="Lời giải gốc của giáo viên (nếu có)",
    )
    existing_solution_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "existing_solution_key",
            "existingSolutionKey",
            "solution_key",
            "solutionKey",
        ),
        description="Đáp án / hướng dẫn giải hiện tại",
    )
    max_score: float = Field(
        default=1.0,
        ge=0.0,
        validation_alias=AliasChoices(
            "max_score", "maxScore", "max_possible_score", "maxPossibleScore"
        ),
        description="Điểm tối đa của câu hỏi",
    )
    total_score: float | None = Field(
        default=None,
        gt=0.0,
        validation_alias=AliasChoices(
            "total_score",
            "totalScore",
            "assignment_total_score",
            "assignmentTotalScore",
        ),
        description="Tổng điểm cả bài/đề, để ước lượng tỷ trọng của câu (None khi chưa rõ)",
    )
    owner_teacher_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "owner_teacher_id", "ownerTeacherId", "teacher_id", "teacherId"
        ),
        description="Giáo viên đang tạo barem: chỉ barem đã chốt của chính giáo viên này (và tri thức dùng chung) được dùng làm tham khảo RAG",
    )


class BatchGenerateRubricsRequest(APIModel):
    """Payload sent by C# Backend when Teacher clicks 'Tự động tạo Barem cho TOÀN BỘ ĐỀ THI'."""

    assignment_id: str | None = Field(
        default="",
        validation_alias=AliasChoices("assignment_id", "assignmentId"),
        description="ID of the assignment or import job",
    )
    job_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("job_id", "jobId"),
        description="Alias for import job ID",
    )
    total_score: float | None = Field(
        default=None,
        gt=0.0,
        validation_alias=AliasChoices(
            "total_score",
            "totalScore",
            "assignment_total_score",
            "assignmentTotalScore",
        ),
        description="Tổng điểm cả bài/đề, để ước lượng tỷ trọng của câu (None khi chưa rõ)",
    )
    questions: list[GenerateRubricRequest] = Field(
        ..., min_length=1, description="List of essay questions to generate rubrics for"
    )
    lesson_context: LessonContext | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "lesson_context", "lessonContext", "session_info", "sessionInfo"
        ),
        description="Thông tin buổi học áp dụng chung cho cả đề thi",
    )
    owner_teacher_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "owner_teacher_id", "ownerTeacherId", "teacher_id", "teacherId"
        ),
        description="Giáo viên đang tạo barem: chỉ barem đã chốt của chính giáo viên này (và tri thức dùng chung) được dùng làm tham khảo RAG",
    )


class BatchGenerateRubricsResponse(APIModel):
    """Response containing generated rubrics for all requested questions in the assignment."""

    status: Literal["success", "error"] = "success"
    assignment_id: str = ""
    job_id: str = ""
    total_generated: int
    rubrics: list[GeneratedRubricResult]


class IngestOfficialRubricRequest(APIModel):
    """Payload sent by C# Backend when Teacher/Admin approves & saves a rubric as Official (is_official=True)."""

    question_id: str = Field(
        ...,
        validation_alias=AliasChoices("question_id", "questionId", "id"),
        description="ID duy nhất của câu hỏi/bài toán trong hệ thống C# Backend",
    )
    raw_problem: str = Field(
        ...,
        validation_alias=AliasChoices(
            "raw_problem",
            "rawProblem",
            "question_content",
            "questionContent",
            "content",
            "problem_text",
        ),
        description="Đề bài gốc (bao gồm công thức LaTeX Markdown)",
    )
    official_solution: str = Field(
        default="",
        validation_alias=AliasChoices(
            "official_solution", "officialSolution", "solution_text", "solutionText"
        ),
        description="Lời giải chi tiết ban đầu để đối chiếu",
    )
    subject: str | None = Field(
        default=None,
        validation_alias=AliasChoices("subject", "subject_name", "subjectName"),
        description="Môn học",
    )
    grade: int | None = Field(
        default=None,
        validation_alias=AliasChoices("grade", "grade_level", "gradeLevel"),
        description="Khối lớp",
    )
    topic: str = Field(
        default="Tổng hợp",
        validation_alias=AliasChoices(
            "topic", "chapter_title", "chapterTitle", "chapter"
        ),
        description="Chuyên đề/Chương",
    )
    sub_topic: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "sub_topic", "subTopic", "lesson_title", "lessonTitle"
        ),
        description="Tên bài học / Dạng bài chi tiết",
    )
    is_official: bool = Field(
        default=True,
        validation_alias=AliasChoices("is_official", "isOfficial"),
        description="Xác nhận barem chuẩn chính thức",
    )
    owner_teacher_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "owner_teacher_id", "ownerTeacherId", "teacher_id", "teacherId"
        ),
        description="Giáo viên chốt barem; barem chỉ được dùng lại cho chính giáo viên này",
    )
    rubric: LLMRubricSynthesisOutput = Field(
        ...,
        validation_alias=AliasChoices(
            "rubric", "rubric_data", "rubricData", "generated_rubric"
        ),
        description="Cấu trúc barem đầy đủ (core_concept, final_answer, strategy_steps, methods)",
    )

    @field_validator("rubric", mode="before")
    @classmethod
    def coerce_rubric_payload(cls, value: Any) -> Any:
        """Allow rubric payload to accept solution_method or raw checkpoints if methods is empty."""
        if isinstance(value, str):
            try:
                import json

                value = json.loads(value)
            except json.JSONDecodeError as error:
                raise ValueError("Rubric must contain valid JSON") from error
        if isinstance(value, dict):
            methods = value.get("methods") or []
            sol_method = value.get("solution_method") or value.get("solutionMethod")
            root_checkpoints = value.get("checkpoints") or value.get("steps") or []
            if not methods:
                if sol_method:
                    value["methods"] = [sol_method]
                elif root_checkpoints:
                    value["methods"] = [
                        {
                            "method_id": "M01",
                            "method_name": "Cách giải chính",
                            "is_primary": True,
                            "checkpoints": root_checkpoints,
                        }
                    ]

            # Remap 'steps' -> 'checkpoints' inside each method (Frontend sends 'steps')
            # Also normalize field names inside each checkpoint:
            #   stepNumber  -> stepOrder
            #   description / criteria -> name
            #   solutionKey -> expectedOutcome
            def _normalize_checkpoint(cp: dict) -> dict:
                if not isinstance(cp, dict):
                    return cp
                result = dict(cp)
                if "stepOrder" not in result and "stepNumber" in result:
                    result["stepOrder"] = result.pop("stepNumber")
                if not result.get("name"):
                    result["name"] = (
                        result.get("description") or result.get("criteria") or ""
                    )
                if not result.get("expectedOutcome") and not result.get(
                    "expected_outcome"
                ):
                    result["expectedOutcome"] = (
                        result.get("solutionKey") or result.get("solution_key") or ""
                    )
                return result

            aliases = {
                "coreConcept": "core_concept",
                "finalAnswer": "final_answer",
                "strategySteps": "strategy_steps",
                "commonPitfalls": "common_pitfalls",
                "solutionMethodName": "method_name",
            }
            for source_key, target_key in aliases.items():
                if target_key not in value and source_key in value:
                    value[target_key] = value[source_key]

            normalized_methods = []
            for m in value.get("methods") or []:
                if isinstance(m, dict):
                    method_aliases = {
                        "methodId": "method_id",
                        "methodName": "method_name",
                        "isPrimary": "is_primary",
                    }
                    for source_key, target_key in method_aliases.items():
                        if target_key not in m and source_key in m:
                            m[target_key] = m[source_key]
                    if "steps" in m and "checkpoints" not in m:
                        m = {**m, "checkpoints": m.pop("steps")}
                    m["checkpoints"] = [
                        _normalize_checkpoint(cp) for cp in (m.get("checkpoints") or [])
                    ]
                normalized_methods.append(m)
            value["methods"] = normalized_methods

            if "checkpoints" not in value:
                primary_method = next(
                    (
                        m
                        for m in normalized_methods
                        if isinstance(m, dict)
                        and (m.get("is_primary") is True or m.get("isPrimary") is True)
                    ),
                    normalized_methods[0] if normalized_methods else None,
                )
                if isinstance(primary_method, dict):
                    value["checkpoints"] = primary_method.get("checkpoints") or []

            if not value.get("method_name") and normalized_methods:
                first_method = normalized_methods[0]
                if isinstance(first_method, dict):
                    value["method_name"] = (
                        first_method.get("method_name")
                        or first_method.get("methodName")
                        or "Cách giải chính"
                    )
        return value


class IngestOfficialRubricResponse(APIModel):
    """Response DTO when official rubric ingestion completes."""

    status: Literal["success", "ignored", "error"] = "success"
    question_id: str
    is_official: bool
    inserted_chunks: int = 0
    message: str = ""


class SingleQuestionGradingRequest(APIModel):
    """Payload sent by C# Backend when Teacher clicks 'AI Chấm Hộ' for a single question."""

    submission_id: str = Field(
        ...,
        validation_alias=AliasChoices(
            "submission_id", "submissionId", "attempt_id", "attemptId"
        ),
        description="ID of the student's submission",
    )
    question_id: str = Field(
        ...,
        validation_alias=AliasChoices("question_id", "questionId", "id"),
        description="ID of the specific essay question",
    )
    raw_problem: str = Field(
        ...,
        validation_alias=AliasChoices(
            "raw_problem",
            "rawProblem",
            "question_content",
            "questionContent",
            "content",
        ),
        description="The problem text and LaTeX formulation",
    )
    max_score: float = Field(
        default=1.0,
        gt=0.0,
        validation_alias=AliasChoices(
            "max_score", "maxScore", "max_possible_score", "maxPossibleScore", "points"
        ),
        description="Max score configured by teacher for this question",
    )

    @field_validator("submission_id", "question_id")
    @classmethod
    def validate_ids(cls, value: str) -> str:
        """Validate and normalize nonempty entity UUIDs."""
        return validate_entity_uuid(value)

    # Input format: either direct text/steps or raw answer text
    student_answer_text: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "student_answer_text",
            "studentAnswerText",
            "answer_text",
            "answerText",
            "solution_text",
        ),
        description="Raw or OCR text/LaTeX of the student's solution",
    )
    student_steps: list[ExtractedStudentStep] | None = Field(
        default=None,
        validation_alias=AliasChoices("student_steps", "studentSteps", "steps"),
        description="Pre-segmented student steps (if available from frontend or OCR)",
    )

    @field_validator("student_steps", mode="before")
    @classmethod
    def coerce_student_steps(cls, value: Any) -> Any:
        """Coerce raw strings or C# StudentStepDto dicts into ExtractedStudentStep dicts."""
        if not value or not isinstance(value, list):
            return value
        coerced = []
        for idx, item in enumerate(value):
            if isinstance(item, str):
                coerced.append(
                    {
                        "step_index": idx + 1,
                        "raw_text": item,
                        "latex_content": item if "$" in item else None,
                        "confidence": 1.0,
                    }
                )
            elif isinstance(item, dict):
                step_idx = (
                    item.get("step_index")
                    or item.get("stepIndex")
                    or item.get("stepNumber")
                    or (idx + 1)
                )
                raw_txt = (
                    item.get("raw_text")
                    or item.get("rawText")
                    or item.get("text")
                    or ""
                )
                latex_cnt = (
                    item.get("latex_content")
                    or item.get("latexContent")
                    or item.get("formulaLatex")
                    or item.get("formula_latex")
                )
                coerced.append(
                    {
                        "step_index": step_idx,
                        "raw_text": raw_txt,
                        "latex_content": latex_cnt,
                        "confidence": item.get("confidence", 1.0),
                    }
                )
            else:
                coerced.append(item)
        return coerced

    # Reference / Barem context (Optional: if C# backend passes teacher's custom rubric checkpoints)
    reference_method: SolutionMethod | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "reference_method", "referenceMethod", "rubric", "Rubric", "solution_method"
        ),
        description="Specific solution method & rubric checkpoints to grade against",
    )

    @field_validator("reference_method", mode="before")
    @classmethod
    def coerce_reference_method(cls, value: Any) -> Any:
        """Coerce the backend reference (primary method + its other accepted methods) into SolutionMethod."""
        if not value or not isinstance(value, dict):
            return value
        method = cls._coerce_method(value)
        raw_alternatives = (
            value.get("alternative_methods", value.get("alternativeMethods")) or []
        )
        if isinstance(method, dict) and isinstance(raw_alternatives, list):
            method = {
                **method,
                "alternative_methods": [
                    {**cls._coerce_method(alt, normalize=True), "is_primary": False}
                    for alt in raw_alternatives
                    if isinstance(alt, dict)
                ],
            }
        return method

    @staticmethod
    def _coerce_method(value: dict, normalize: bool = False) -> Any:
        """Coerce one method dictionary with checkpoints into SolutionMethod fields."""

        # If it's already a valid SolutionMethod dict
        if not normalize and "method_id" in value and "checkpoints" in value:
            return value

        # If passed from Backend as { checkpoints: [...] }
        raw_cps = (
            value.get("checkpoints") or value.get("Steps") or value.get("steps") or []
        )
        checkpoints = []
        for idx, cp in enumerate(raw_cps):
            if isinstance(cp, dict):
                step_ord = (
                    cp.get("step_order")
                    or cp.get("stepOrder")
                    or cp.get("stepNumber")
                    or cp.get("step_number")
                    or (idx + 1)
                )
                cp_name = (
                    cp.get("name")
                    or cp.get("description")
                    or cp.get("Description")
                    or f"Bước {step_ord}"
                )
                exp_outcome = (
                    cp.get("expected_outcome")
                    or cp.get("expectedOutcome")
                    or cp.get("solutionKey")
                    or cp.get("SolutionKey")
                    or cp_name
                )
                max_sc = float(
                    cp.get("max_score")
                    or cp.get("maxScore")
                    or cp.get("points")
                    or cp.get("score")
                    or 0.0
                )
                rel_wt = (
                    float(
                        cp["relative_weight"]
                        if cp.get("relative_weight") is not None
                        else cp["relativeWeight"]
                    )
                    if (
                        cp.get("relative_weight") is not None
                        or cp.get("relativeWeight") is not None
                    )
                    else None
                )
                checkpoints.append(
                    {
                        "step_order": step_ord,
                        "name": cp_name,
                        "expected_outcome": exp_outcome,
                        "max_score": max_sc,
                        "relative_weight": rel_wt,
                        "is_mandatory": cp.get(
                            "is_mandatory", cp.get("isMandatory", True)
                        ),
                        "criteria": cp.get("criteria", ""),
                    }
                )

        return {
            "method_id": value.get("method_id", value.get("methodId", "M01")),
            "method_name": value.get("method_name")
            or value.get("methodName")
            or ("Phương pháp chuẩn"),
            "is_primary": value.get("is_primary", value.get("isPrimary", False)),
            "checkpoints": checkpoints,
            "common_pitfalls": _clean_common_pitfalls(
                value.get("common_pitfalls", value.get("commonPitfalls"))
            ),
        }

    lesson_context: LessonContext | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "lesson_context", "lessonContext", "session_info", "sessionInfo"
        ),
        description="Thông tin buổi học từ bảng Lessons để bổ trợ RAG khi chưa có Barem",
    )


class SingleQuestionGradingResponse(APIModel):
    """Synchronous response for Teacher Review UI."""

    status: Literal["success", "error"] = "success"
    submission_id: str
    question_id: str
    result: EssayGradingResult


class SubmissionBatchGradingRequest(APIModel):
    """Payload when teacher clicks 'Chấm toàn bộ bài tự luận của học sinh này'."""

    submission_id: str = Field(..., description="ID of the student's submission")
    questions: list[SingleQuestionGradingRequest] = Field(
        ...,
        min_length=1,
        description="List of essay questions within this submission to be graded",
    )

    @field_validator("submission_id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        """Validate and normalize the submission UUID."""
        return validate_entity_uuid(value)

    @model_validator(mode="after")
    def validate_submission_scope(self) -> "SubmissionBatchGradingRequest":
        """Reject questions that belong to another submission."""
        if any(q.submission_id != self.submission_id for q in self.questions):
            raise ValueError("Every question must belong to the enclosing submission")
        return self


class SubmissionBatchGradingResponse(APIModel):
    """Response containing grading results for all requested questions in the submission."""

    status: Literal["success", "error"] = "success"
    submission_id: str
    total_questions: int
    results: list[EssayGradingResult]


class StudentOcrRequest(APIModel):
    """Request payload to OCR handwritten or captured student answer image."""

    image_url: str | None = Field(
        default=None, description="Public/S3 URL of the student solution image"
    )
    image_base64: str | None = Field(
        default=None,
        description="Base64 data of image (e.g. data:image/png;base64,...)",
    )
    question_id: str | None = Field(
        default=None, description="Optional question ID for tracking"
    )


class StudentOcrResponse(APIModel):
    """Response containing extracted student text/LaTeX and structured steps."""

    status: Literal["success", "error"] = "success"
    raw_text: str = Field(description="Full text / LaTeX content extracted from image")
    latex_content: str | None = Field(
        default=None, description="Cleaned LaTeX content if math formulas detected"
    )
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    student_steps: list[ExtractedStudentStep] = Field(
        default_factory=list,
        description="Extracted line-by-line steps ready for grading",
    )
