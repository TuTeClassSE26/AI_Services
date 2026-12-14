"""Versioned seed rubric and hierarchical knowledge chunk contracts."""

from typing import Any, Literal

from pydantic import (
    AliasChoices,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
)

from app.schemas.common import APIModel, to_camel

# ---------------------------------------------------------------------------
# 1. Distilled Rubric & Source Document Models (Tương thích chuẩn seed_rubrics)
# ---------------------------------------------------------------------------


# Common student mistakes per rubric: generation, ingest, grading and the backend all keep at most this many.
MAX_COMMON_PITFALLS = 5


class RubricMetadata(APIModel):
    """Metadata của bài toán gốc thu thập từ nguồn ngoài hoặc giáo viên"""

    subject: str = Field(..., description="Môn học (Toán, Lý, Hóa)")
    grade: int = Field(..., ge=1, le=12, description="Khối lớp (1-12)")
    topic: str = Field(..., description="Chuyên đề / Chương")
    sub_topic: str | None = Field(None, description="Dạng bài / Bài học chi tiết")
    difficulty_level: str | None = Field(
        "Thông hiểu", description="Nhận biết, Thông hiểu, Vận dụng, Vận dụng cao"
    )
    source_url: str | None = Field(None, description="URL nguồn gốc (nếu có)")
    source_provider: str = Field(
        "VietJack", description="Đơn vị cung cấp nguồn (VietJack, Teacher, SGK...)"
    )
    source_quality_rank: int = Field(
        4, description="Thứ hạng chất lượng nguồn (1: Giáo viên -> 4: Web)"
    )
    question_type: Literal["essay", "mcq"] = Field(
        "essay", description="Dạng câu: essay (tự luận) hoặc mcq (trắc nghiệm)"
    )
    source_type: str | None = Field(None, description="Nguồn sách: SGK, SBT, CD...")
    owner_teacher_id: str | None = Field(
        None,
        description="Giáo viên sở hữu barem đã chốt; None = tri thức dùng chung (seed/SGK)",
    )


class SearchContext(APIModel):
    """Ngữ cảnh tìm kiếm thô ban đầu"""

    keywords: list[str] = Field(
        default_factory=list, description="Danh sách từ khóa đại diện"
    )
    embedding_text: str | None = Field(
        None, description="Text tóm tắt phục vụ embedding sơ bộ"
    )


class RawData(APIModel):
    """Dữ liệu gốc được bảo toàn nguyên vẹn"""

    raw_problem: str = Field(
        ..., description="Đề bài gốc (bao gồm công thức LaTeX Markdown)"
    )
    official_solution: str = Field(
        ..., description="Lời giải chi tiết ban đầu để đối chiếu"
    )
    options: dict[str, str] = Field(
        default_factory=dict,
        description="Các phương án A/B/C/D (chỉ có ở câu trắc nghiệm)",
    )


class SemanticCheckpoint(APIModel):
    """
    Tiêu chí chuyên môn từng bước (Không fix cứng điểm số).
    Điểm số sẽ được scale động theo Question Max Score ở tầng Runtime.
    """

    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="ignore"
    )

    step_order: int = Field(
        1, ge=1, description="Thứ tự bước trong lời giải (1-indexed)"
    )
    name: str = Field(
        ...,
        description="Tên hoặc tiêu đề ngắn gọn mô tả thao tác của bước (VD: 'Phương trình tham số đường thẳng AB')",
    )
    expected_outcome: str = Field(
        ...,
        description="BẮT BUỘC: Nội dung lời giải chi tiết, công thức biến đổi toán học, phương trình hoặc đáp số cụ thể của bước đó bọc trong LaTeX $...$ (VD: '$\\ell(t) = A + t\\overrightarrow{AB} = (120+60t, -50+80t)$'). KHÔNG ĐƯỢC để trống hoặc chỉ ghi 'Đúng'.",
        validation_alias=AliasChoices(
            "expected_outcome",
            "expectedOutcome",
            "solution_key",
            "solutionKey",
            "outcome",
        ),
    )
    criteria: str = Field("", description="Tiêu chí chấm chi tiết của bước")
    detailed_explanation: str | None = Field(
        None, description="Giải thích chi tiết các bước biến đổi nếu có"
    )
    max_score: float = Field(0.0, ge=0.0, description="Điểm tối đa của bước đó")
    is_mandatory: bool = Field(True, description="Bước bắt buộc phải có hay bước phụ")
    relative_weight: float | None = Field(
        None, description="Tỷ trọng điểm tương đối (nếu có chia nhỏ)"
    )

    @model_serializer(mode="wrap")
    def serialize_with_compat(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, Any]:
        """Emit canonical checkpoint fields with legacy-compatible aliases."""
        data = handler(self)
        if not isinstance(data, dict):
            raise ValueError("Checkpoint serialization must return an object")
        if isinstance(data, dict):
            val = (
                data.get("expectedOutcome")
                or data.get("expected_outcome")
                or data.get("solutionKey")
                or ""
            )
            data["expectedOutcome"] = val
            data["expected_outcome"] = val
            data["solutionKey"] = val
        return data


class SolutionMethod(APIModel):
    """Một phương pháp/cách giải cụ thể cho bài toán"""

    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="ignore"
    )

    method_id: str = Field("M01", description="Mã định danh phương pháp (VD: M01, M02)")
    method_name: str = Field(
        "Cách giải chính", description="Tên phương pháp (VD: Cách 1: Đạo hàm cấp 2)"
    )
    is_primary: bool = Field(
        default=False, description="Có phải cách giải chính / chuẩn hay không"
    )
    checkpoints: list[SemanticCheckpoint] = Field(
        default_factory=list, description="Danh sách các mốc đánh giá của phương pháp"
    )
    common_pitfalls: list[str] = Field(
        default_factory=list,
        description=(
            "Lỗi sai hay gặp của học sinh, gửi kèm barem khi chấm để AI biết cần soi chỗ nào. "
            "Ở kho tri thức, lỗi sai nằm ở cấp barem (DistilledRubric.common_pitfalls)."
        ),
    )
    alternative_methods: list["SolutionMethod"] = Field(
        default_factory=list,
        description=(
            "Khi chấm: các cách giải khác được chấp nhận của cùng đề (mỗi cách có mốc riêng); "
            "AI chọn cách học sinh đã dùng. Để trống ở kho tri thức."
        ),
    )


class DistilledRubric(APIModel):
    """Barem chắt lọc bởi LLM hoặc giáo viên biên soạn"""

    core_concept: str = Field(..., description="Khái niệm/Định lý/Công thức mấu chốt")
    final_answer: str = Field(
        ..., description="Đáp số cuối cùng chuẩn xác (LaTeX Markdown)"
    )
    strategy_steps: list[str] = Field(
        default_factory=list, description="Các bước chiến lược tổng quan"
    )
    methods: list[SolutionMethod] = Field(
        default_factory=list, description="Các cách giải khả dĩ"
    )
    common_pitfalls: list[str] = Field(
        default_factory=list, description="Các lỗi sai thường gặp của học sinh"
    )
    correct_option: str | None = Field(
        None, description="Phương án đúng (chỉ có ở câu trắc nghiệm)"
    )
    explanation: str | None = Field(
        None, description="Giải thích đáp án (chỉ có ở câu trắc nghiệm)"
    )


class DistilledRubricDocument(APIModel):
    """Cấu trúc hoàn chỉnh của 1 Record tri thức trong Knowledge Base"""

    schema_version: str = Field("1.0.0", alias="$schema_version")
    id: str = Field(
        ..., description="ID duy nhất của bài toán (VD: TOAN_12_C01_B01_001)"
    )
    metadata: RubricMetadata
    search_context: SearchContext
    raw_data: RawData
    distilled_rubric: DistilledRubric


# ---------------------------------------------------------------------------
# 2. Hierarchical Chunk Models (Phục vụ pgvector + Hybrid Search)
# ---------------------------------------------------------------------------


class ChunkPayload(APIModel):
    """Metadata và nội dung chi tiết đính kèm vào mỗi Vector Chunk"""

    doc_id: str = Field(..., description="ID của bài toán gốc (Parent Document ID)")
    chunk_type: Literal["PARENT_DOC", "CHILD_METHOD"] = Field(
        ..., description="Cấp bậc của chunk"
    )
    subject: str = Field(..., description="Môn học")
    grade: int = Field(..., description="Khối lớp")
    topic: str = Field(..., description="Chuyên đề")
    sub_topic: str | None = None
    difficulty_level: str | None = None
    method_id: str | None = Field(
        None, description="Mã phương pháp (chỉ có ở CHILD_METHOD)"
    )
    method_name: str | None = Field(
        None, description="Tên phương pháp (chỉ có ở CHILD_METHOD)"
    )
    core_concept: str
    final_answer: str
    raw_problem: str
    checkpoints: list[SemanticCheckpoint] = Field(default_factory=list)
    strategy_steps: list[str] = Field(default_factory=list)
    common_pitfalls: list[str] = Field(default_factory=list)
    owner_teacher_id: str | None = None
    keywords: list[str] = Field(default_factory=list)
    source_quality_rank: int = 4
    question_type: str = Field(
        "essay", description="essay hoặc mcq; chunk cũ không có trường này là essay"
    )
    options: dict[str, str] = Field(default_factory=dict)
    correct_option: str | None = None
    explanation: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class KnowledgeChunk(APIModel):
    """Mô hình đại diện cho 1 Chunk sẵn sàng được Embedding và lưu vào pgvector"""

    chunk_id: str = Field(
        ...,
        description="ID duy nhất của Chunk (VD: TOAN_12_C01_B01_001_PARENT hoặc TOAN_12_C01_B01_001_M01)",
    )
    doc_id: str = Field(..., description="ID bài toán cha")
    chunk_type: Literal["PARENT_DOC", "CHILD_METHOD"]

    # Text tổng hợp giàu ngữ cảnh được đưa vào mô hình Embedding (Voyage / OpenAI / Gemini)
    embedding_text: str = Field(
        ..., description="Văn bản đã qua context synthesis để tính vector embedding"
    )

    # Text dùng cho BM25 / Full-text search (loại bỏ nhiễu hoặc giữ các keyword quan trọng)
    search_text: str = Field(..., description="Văn bản tối ưu cho BM25 search")

    # Payload đầy đủ phục vụ RAG retrieval & Prompt context generation
    payload: ChunkPayload
