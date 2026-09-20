# Chiến Lược Xử Lý Dữ Liệu VietJack (Toán - Lý - Hóa) & pgvector Cho Chấm Tự Luận Từng Bước

Tài liệu quy định quy trình xử lý dữ liệu từ VietJack theo mô hình **LLM Distillation (Barem & Hướng giải - Step-by-step Rubric)** phục vụ bài toán chấm tự luận từng bước (STEM Step-by-step Grading), trong đó **Tiêu chí chuyên môn (Checkpoints)** được tách biệt hoàn toàn khỏi **Chính sách phân bổ trọng số điểm (Weighting Policy)**.

---

## 1. Tổng Quan Luồng Xử Lý (Data Pipeline Flow)

```text
[VietJack Raw Pages] (Toán/Lý/Hóa theo chuyên đề)
         │
         ▼ (Phase 1: Thu thập & Pilot Staging)
[Raw Document Archive]
   ├─ raw_problem (Đề gốc + công thức LaTeX)
   ├─ official_solution (Lời giải chi tiết gốc từ VietJack)
   └─ metadata (Môn, Lớp, Chuyên đề, URL)
         │
         ▼ (Phase 2: LLM Distillation / Barem Extraction)
[Structured Rubric Record (JSON)]
   ├─ Core Concept & Strategy (Hướng tư duy & Chiến lược)
   ├─ Semantic Checkpoints (Từng bước tư duy & Biểu thức toán học bắt buộc - Không fix cứng điểm)
   ├─ Alternative Methods (Cách 1, Cách 2 nếu có)
   └─ Common Pitfalls (Lỗi sai thường gặp & Lưu ý sư phạm)
         │
         ▼ (Phase 3: Semantic & Unit Chunking)
[Knowledge Chunks] (1 Bài toán = 1 Document / Tách Method thành Child Chunks)
         │
         ▼ (Phase 4: Embedding & Vector Storage)
[PostgreSQL + pgvector] (Voyage-4 / HNSW Index)
```

---

## 2. Chi Tiết Các Giai Đoạn

### Giai Đoạn 1: Thu Thập Dữ Liệu (Scrape & Raw Staging)

1. **Phạm vi giai đoạn đầu (Pilot Scope):**
   * Ưu tiên các bài toán **thuần đại số, giải phương trình/hệ phương trình, lý thuyết, bài tập tính toán định lượng** thuộc chương trình THPT (Toán - Lý - Hóa).
   * Thu thập theo chùm chuyên đề (50 - 100 bài) để làm bộ benchmark chuẩn.
2. **Nguyên tắc bảo toàn dữ liệu gốc (Ground-Truth Preservation):**
   * Bắt buộc lưu nguyên vẹn:
     * `raw_problem`: Đề bài gốc.
     * `official_solution`: Lời giải chi tiết ban đầu từ nguồn tham khảo để phục vụ đối chiếu chéo khi học sinh khiếu nại hoặc kiểm thử.

---

### Giai Đoạn 2: AI Distillation & Nguyên Tắc Tách Rời Trọng Số

> **Nguyên tắc cốt lõi:** Không có công thức chung cố định cho điểm số của từng bước (mỗi giáo viên/đề thi có thang điểm và mức độ ưu tiên khác nhau). Vì vậy:
> - **Knowledge Base (JSON):** Chỉ lưu **Nội dung chuyên môn thuần túy** (các bước biến đổi, công thức mốc, điều kiện cần/đủ).
> - **Chính sách điểm (Scoring Policy):** Được cấu hình động ở tầng Runtime hoặc do Giáo viên thiết lập.

1. **Chuẩn hóa công thức:**
   * Mọi biểu thức toán/lý/hóa chuyển sang chuẩn **LaTeX Markdown** (`$...$` cho inline, `$$...$$` cho block).
2. **Schema JSON chuẩn hoàn chỉnh cho 1 Record (Không gắn chết điểm):**

```json
{
  "$schema_version": "1.0.0",
  "id": "TOAN_12_HAMSO_CUCTRI_001",
  "metadata": {\
  \
  \/6\
    "subject": "Toán",
    "grade": 12,
    "topic": "Hàm số và đồ thị",
    "sub_topic": "Cực trị hàm số bậc ba chứa tham số",
    "difficulty_level": "Vận dụng",
    "source_url": "https://vietjack.com/...",
    "source_provider": "VietJack"
  },
  "search_context": {
    "keywords": ["cực trị", "hàm bậc ba", "tham số m", "đạo hàm cấp hai"],
    "embedding_text": "Môn: Toán 12. Chủ đề: Cực trị hàm số bậc ba chứa tham số. Đề bài: Tìm tham số m để hàm số y = x^3 - 3mx^2 + 3(m^2-1)x đạt cực đại tại x = 1. Phương pháp: Sử dụng đạo hàm cấp 1 tìm điều kiện cần và đạo hàm cấp 2 để kiểm tra điều kiện cực đại."
  },
  "raw_data": {
    "raw_problem": "Tìm tất cả các giá trị của tham số $m$ để hàm số $y = x^3 - 3mx^2 + 3(m^2-1)x$ đạt cực đại tại $x = 1$.",
    "official_solution": "Tập xác định $D = \\mathbb{R}$. Ta có $y' = 3x^2 - 6mx + 3(m^2 - 1)$..."
  },
  "distilled_rubric": {
    "core_concept": "Hàm số đạt cực trị tại $x_0$: điều kiện cần $y'(x_0) = 0$, điều kiện đủ $y''(x_0) < 0$ cho cực đại.",
    "final_answer": "$m = 0$",
    "strategy_steps": [
      "Bước 1: Tính đạo hàm $y'$ và $y''$.",
      "Bước 2: Giải điều kiện cần $y'(1) = 0$ tìm $m$.",
      "Bước 3: Dùng điều kiện đủ $y''(1) < 0$ để kết luận."
    ],
    "methods": [
      {
        "method_id": "M01",
        "method_name": "Cách 1: Sử dụng đạo hàm cấp hai (Dấu hiệu 2)",
        "checkpoints": [
          {
            "step_order": 1,
            "name": "Tính đạo hàm cấp 1 và cấp 2",
            "expected_outcome": "$y' = 3x^2 - 6mx + 3(m^2 - 1)$; $y'' = 6x - 6m$",
            "is_mandatory": true
          },
          {
            "step_order": 2,
            "name": "Giải điều kiện cần y'(1) = 0",
            "expected_outcome": "$3m^2 - 6m = 0 \\iff m=0$ hoặc $m=2$",
            "is_mandatory": true
          },
          {
            "step_order": 3,
            "name": "Kiểm tra điều kiện đủ & Kết luận",
            "expected_outcome": "Với $m=0 \\Rightarrow y''(1) = -6 < 0$ (nhận). Với $m=2 \\Rightarrow y''(1) = 6 > 0$ (loại). Kết luận $m=0$.",
            "is_mandatory": true
          }
        ]
      }
    ],
    "common_pitfalls": [
      "Quên kiểm tra lại điều kiện đủ dẫn đến nhận cả $m=2$.",
      "Nhầm lẫn dấu của $y''(x_0)$ giữa cực đại ($y'' < 0$) và cực tiểu ($y'' > 0$)."
    ]
  }
}
```

---

### Giai Đoạn 3: Cơ Chế Điểm Động Cơ Bản (Dynamic Score Input)

> **Mục tiêu giai đoạn này:** Chỉ cần **tránh hard-code điểm chết** trong Database.

* **Trong Database (JSON):** Không lưu điểm số của từng bước.
* **Khi Chấm Bài (Runtime):** 
  * Người dùng / Giáo viên truyền vào `max_score` của câu hỏi (hoặc hệ thống dùng mặc định `max_score = 1.0`).
  * LLM hoặc Engine chấm sẽ tự động phân bổ tỷ lệ hợp lý theo số bước cần làm mà không bị gò bó bởi con số cố định.

---

### Giai Đoạn 4: Chunking, Lưu Trữ & Indexing (PostgreSQL + pgvector)

1. **Unit Chunking (Đơn vị cơ sở):**
   * 1 Record = 1 Document độc lập chứa đầy đủ `raw_data` và `distilled_rubric`.
   * Nếu có nhiều cách giải (`methods`), tách thành các Child Chunks mang `method_name` riêng biệt.
2. **Tách riêng Nội dung Embedding vs Nội dung Grading Context:**
   * **Text nạp vào Embedding (để tìm kiếm):**
     `[Toán 12] [Chuyên đề: Cực trị hàm số] Đề: {raw_problem} | Khái niệm: {core_concept} | Hướng giải: {strategy_steps}`
   * **Payload trả về cho LLM chấm:** Toàn bộ Object JSON (Checkpoints, Lời giải gốc, Lỗi sai).
3. **Lưu trữ pgvector:**
   * Cột `embedding` vector 1024 chiều (Voyage AI), index HNSW (`m=16`, `ef_construction=64`).
   * Cột `metadata` và `rubric_data` lưu dưới dạng `JSONB`.
