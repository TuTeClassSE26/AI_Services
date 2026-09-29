from typing import List, Optional, Literal, Dict, Any
from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# 1. Distilled Rubric & Source Document Models (Tương thích chuẩn seed_rubrics)
# ---------------------------------------------------------------------------

class RubricMetadata(BaseModel):
    """Metadata của bài toán gốc thu thập từ nguồn ngoài hoặc giáo viên"""
    subject: str = Field(..., description="Môn học (Toán, Lý, Hóa)")
    grade: int = Field(..., ge=1, le=12, description="Khối lớp (1-12)")
    topic: str = Field(..., description="Chuyên đề / Chương")
    sub_topic: Optional[str] = Field(None, description="Dạng bài / Bài học chi tiết")
    difficulty_level: Optional[str] = Field("Thông hiểu", description="Nhận biết, Thông hiểu, Vận dụng, Vận dụng cao")
    source_url: Optional[str] = Field(None, description="URL nguồn gốc (nếu có)")
    source_provider: str = Field("VietJack", description="Đơn vị cung cấp nguồn (VietJack, Teacher, SGK...)")
    source_quality_rank: int = Field(4, description="Thứ hạng chất lượng nguồn (1: Giáo viên -> 4: Web)")


class SearchContext(BaseModel):
    """Ngữ cảnh tìm kiếm thô ban đầu"""
    keywords: List[str] = Field(default_factory=list, description="Danh sách từ khóa đại diện")
    embedding_text: Optional[str] = Field(None, description="Text tóm tắt phục vụ embedding sơ bộ")


class RawData(BaseModel):
    """Dữ liệu gốc được bảo toàn nguyên vẹn"""
    raw_problem: str = Field(..., description="Đề bài gốc (bao gồm công thức LaTeX Markdown)")
    official_solution: str = Field(..., description="Lời giải chi tiết ban đầu để đối chiếu")


class SemanticCheckpoint(BaseModel):
    """
    Tiêu chí chuyên môn từng bước (Không fix cứng điểm số).
    Điểm số sẽ được scale động theo Question Max Score ở tầng Runtime.
    """
    step_order: int = Field(..., ge=1, description="Thứ tự bước trong lời giải (1-indexed)")
    name: str = Field(..., description="Tên bước / Mục tiêu của bước")
    expected_outcome: str = Field(..., description="Kết quả hoặc biểu thức toán học kỳ vọng (LaTeX)")
    is_mandatory: bool = Field(True, description="Bước bắt buộc phải có hay bước phụ")
    relative_weight: Optional[float] = Field(None, ge=0.0, le=1.0, description="Tỷ trọng điểm tương đối (nếu có chia nhỏ)")


class SolutionMethod(BaseModel):
    """Một phương pháp/cách giải cụ thể cho bài toán"""
    method_id: str = Field(..., description="Mã định danh phương pháp (VD: M01, M02)")
    method_name: str = Field(..., description="Tên phương pháp (VD: Cách 1: Đạo hàm cấp 2)")
    checkpoints: List[SemanticCheckpoint] = Field(default_factory=list, description="Danh sách các mốc đánh giá của phương pháp")


class DistilledRubric(BaseModel):
    """Barem chắt lọc bởi LLM hoặc giáo viên biên soạn"""
    core_concept: str = Field(..., description="Khái niệm/Định lý/Công thức mấu chốt")
    final_answer: str = Field(..., description="Đáp số cuối cùng chuẩn xác (LaTeX Markdown)")
    strategy_steps: List[str] = Field(default_factory=list, description="Các bước chiến lược tổng quan")
    methods: List[SolutionMethod] = Field(default_factory=list, description="Các cách giải khả dĩ")
    common_pitfalls: List[str] = Field(default_factory=list, description="Các lỗi sai thường gặp của học sinh")


class DistilledRubricDocument(BaseModel):
    """Cấu trúc hoàn chỉnh của 1 Record tri thức trong Knowledge Base"""
    model_config = ConfigDict(populate_by_name=True)

    schema_version: str = Field("1.0.0", alias="$schema_version")
    id: str = Field(..., description="ID duy nhất của bài toán (VD: TOAN_12_C01_B01_001)")
    metadata: RubricMetadata
    search_context: SearchContext
    raw_data: RawData
    distilled_rubric: DistilledRubric


# ---------------------------------------------------------------------------
# 2. Hierarchical Chunk Models (Phục vụ pgvector + Hybrid Search)
# ---------------------------------------------------------------------------

class ChunkPayload(BaseModel):
    """Metadata và nội dung chi tiết đính kèm vào mỗi Vector Chunk"""
    doc_id: str = Field(..., description="ID của bài toán gốc (Parent Document ID)")
    chunk_type: Literal["PARENT_DOC", "CHILD_METHOD"] = Field(..., description="Cấp bậc của chunk")
    subject: str = Field(..., description="Môn học")
    grade: int = Field(..., description="Khối lớp")
    topic: str = Field(..., description="Chuyên đề")
    sub_topic: Optional[str] = None
    difficulty_level: Optional[str] = None
    method_id: Optional[str] = Field(None, description="Mã phương pháp (chỉ có ở CHILD_METHOD)")
    method_name: Optional[str] = Field(None, description="Tên phương pháp (chỉ có ở CHILD_METHOD)")
    core_concept: str
    final_answer: str
    raw_problem: str
    checkpoints: List[SemanticCheckpoint] = Field(default_factory=list)
    common_pitfalls: List[str] = Field(default_factory=list)
    keywords: List[str] = Field(default_factory=list)
    source_quality_rank: int = 4
    extra: Dict[str, Any] = Field(default_factory=dict)


class KnowledgeChunk(BaseModel):
    """Mô hình đại diện cho 1 Chunk sẵn sàng được Embedding và lưu vào pgvector"""
    chunk_id: str = Field(..., description="ID duy nhất của Chunk (VD: TOAN_12_C01_B01_001_PARENT hoặc TOAN_12_C01_B01_001_M01)")
    doc_id: str = Field(..., description="ID bài toán cha")
    chunk_type: Literal["PARENT_DOC", "CHILD_METHOD"]
    
    # Text tổng hợp giàu ngữ cảnh được đưa vào mô hình Embedding (Voyage / OpenAI / Gemini)
    embedding_text: str = Field(..., description="Văn bản đã qua context synthesis để tính vector embedding")
    
    # Text dùng cho BM25 / Full-text search (loại bỏ nhiễu hoặc giữ các keyword quan trọng)
    search_text: str = Field(..., description="Văn bản tối ưu cho BM25 search")
    
    # Payload đầy đủ phục vụ RAG retrieval & Prompt context generation
    payload: ChunkPayload
