# Hợp Đồng Giao Tiếp Kỹ Thuật (Integration Contract): AI Services ⟷ Backend (C#) ⟷ Frontend (Web UI)
## Tính Năng: AI Hỗ Trợ Chấm Tự Luận STEM Theo Yêu Cầu Của Giáo Viên (On-demand Teacher-Assisted Grading)

> **Mục tiêu:** Tài liệu này quy định chi tiết định dạng dữ liệu (Payload), API endpoint, cơ chế tương tác UI/UX và các kịch bản lỗi giữa 3 bên: **Frontend (Web/React/Vue)**, **Backend (ASP.NET Core C#)** và **AI Services (FastAPI/Python)**.
> 
> **Triết lý cốt lõi:**
> 1. AI không tự động chốt điểm: **AI chỉ Đề xuất Điểm + Chỉ ra bước Đúng/Sai/Lỗi dây chuyền**.
> 2. Mọi tác vụ AI chỉ chạy khi **Giáo viên chủ động bấm nút** (On-demand).
> 3. Giáo viên luôn có toàn quyền: **Áp dụng gợi ý** hoặc **Tự sửa điểm & nhận xét trong 1 giây**.

---

## 1. Kiến Trúc Tương Tác Giữa Frontend ⟷ Backend (C#) ⟷ AI Services

```text
[ FRONTEND WEB UI ]
       │
       ├─► 🟢 Action 1: POST /api/teacher/grading/attempts/{id}/questions/{qId}/evaluate-ai
       │          └─► IEssayGradingAiClient ──(HTTP Sync ~1.2s)──► FastAPI (/evaluate-single-question)
       │          └─► Trả về & tạm lưu: AiSuggestedScore + AiFeedbackJson (JSONB)
       │
       ├─► 🟡 Action 2: POST /api/teacher/grading/attempts/{id}/evaluate-all-ai
       │          └─► IEssayGradingAiClient ──(HTTP Sync ~2.5s)──► FastAPI (/evaluate-submission-questions)
       │          └─► Chấm song song toàn bộ câu tự luận của 1 bài thi
       │
       ├─► 🔵 Action 3: POST /api/teacher/grading/assignments/{id}/batch-grade-ai
       │          └─► Transactional Outbox ──► RabbitMQ (Exchange: ai.events / Key: ai.essay-grading.requested)
       │          └─► Hàng đợi nền xử lý bất đồng bộ cho toàn bộ lớp học
       │
       ├─► ✏️ Confirm / Override: PUT /api/teacher/grading/attempts/{id}/questions/{qId}/confirm
       │          └─► Input: FinalScore, FeedbackComment, GradedBy
       │          └─► Lưu: Score = FinalScore, Feedback = FeedbackComment
       │          └─► Phân loại: AI_ASSISTED_APPROVED (nếu giữ nguyên điểm AI) | AI_OVERRIDDEN (nếu sửa)
       │
       └─► 🏁 Finalize Attempt: PUT /api/teacher/grading/attempts/{id}/finalize
                  └─► Tính tổng điểm, chốt trạng thái GRADED cho bài làm
```

---

## 2. Chi Tiết API Contract: Action 1 (Soi 1 Câu Tự Luận)

### `POST /api/v1/essay-grading/evaluate-single-question`

### 2.1. Request Payload (Backend C# ➔ AI Services)

```json
{
  "submission_id": "SUB_NGUYEN_VAN_A_001",
  "question_id": "Q_HAMSO_04",
  "raw_problem": "Tìm tham số $m$ để hàm số $y = x^3 - 3mx^2 + 3(m^2-1)x$ đạt cực đại tại $x = 1$.",
  "max_score": 2.0,
  "student_answer_text": "y' = 3x^2 - 6mx + 3(m^2-1)\nĐể cực đại tại x=1 thì y'(1)=0 <=> 3m^2 - 6m = 0 <=> m = 0 hoặc m = 2.",
  "student_steps": null,
  "reference_method": null
}
```

#### Bảng giải thích trường dữ liệu:
| Trường | Kiểu dữ liệu | Bắt buộc | Ý nghĩa / Ghi chú |
|---|---|---|---|
| `submission_id` | `string` | **Có** | ID bài nộp của học sinh (để tracking audit log). |
| `question_id` | `string` | **Có** | ID câu hỏi trong đề thi. |
| `raw_problem` | `string` | **Có** | Đề bài gốc (chứa công thức LaTeX dạng `$formula$`). |
| `max_score` | `float` | **Có** | Điểm tối đa của câu hỏi do giáo viên thiết lập (ví dụ: `2.0`, `1.5`, `1.0`). |
| `student_answer_text` | `string` | *Tùy chọn* | Chuỗi bài làm học sinh (gõ tay hoặc kết quả OCR text). Tự động tách dòng thành các bước nếu không truyền `student_steps`. |
| `student_steps` | `array` | *Tùy chọn* | Danh sách bước đã được chia sẵn (nếu FE/BE đã bóc tách từng step). |
| `reference_method` | `object` | *Tùy chọn* | Barem chuẩn của giáo viên (nếu giáo viên đã biên soạn barem riêng, truyền vào đây để AI chấm theo đúng barem đó). Nếu `null`, AI tự dùng barem chuẩn trong Knowledge Base. |

---

### 2.2. Response Payload (AI Services ➔ Backend C# ➔ Frontend UI)

```json
{
  "status": "success",
  "submission_id": "SUB_NGUYEN_VAN_A_001",
  "question_id": "Q_HAMSO_04",
  "result": {
    "detected_method_name": "Đạo hàm cấp 1 tìm điều kiện cần & cấp 2 kiểm tra cực trị",
    "method_match_confidence": 0.95,
    "max_possible_score": 2.0,
    "suggested_score": 1.33,
    "review_status": "MEDIUM_RISK_REVIEW_RECOMMENDED",
    "step_evaluations": [
      {
        "step_index": 1,
        "matched_key_step_id": "STEP_01",
        "status": "CORRECT",
        "is_first_meaningful_error": false,
        "consequential_error": false,
        "deduction": 0.0,
        "feedback": "Đạt mốc: Tính đạo hàm y' và thiết lập phương trình y'(1) = 0",
        "verifier_type": "DETERMINISTIC_ALGEBRA",
        "evidence": "Phương trình 3m^2 - 6m = 0 biến đổi chính xác.",
        "confidence": 0.95
      },
      {
        "step_index": 2,
        "matched_key_step_id": "STEP_02",
        "status": "CORRECT",
        "is_first_meaningful_error": false,
        "consequential_error": false,
        "deduction": 0.0,
        "feedback": "Đạt mốc: Giải phương trình tìm ra m = 0 và m = 2",
        "verifier_type": "DETERMINISTIC_ALGEBRA",
        "evidence": null,
        "confidence": 0.95
      },
      {
        "step_index": 3,
        "matched_key_step_id": "STEP_03",
        "status": "SKIPPED",
        "is_first_meaningful_error": true,
        "consequential_error": false,
        "deduction": 0.67,
        "feedback": "Học sinh bỏ sót bước: Kiểm tra lại điều kiện đủ y''(1) < 0 để loại m = 2 và kết luận m = 0.",
        "verifier_type": "LLM_ADJUDICATOR",
        "evidence": "Bài làm dừng lại ở m=0, m=2 mà không kiểm tra cực đại/cực tiểu.",
        "confidence": 0.92
      }
    ],
    "teacher_review_reasons": [
      "Học sinh chưa hoàn thành bước kiểm tra điều kiện đủ"
    ],
    "tier1_fully_resolved": false,
    "llm_adjudication_used": true,
    "token_usage": 320,
    "latency_ms": 1150
  }
}
```

#### Định nghĩa Enums quan trọng cho Frontend render UI:
* **`step_evaluations[].status`**:
  * `CORRECT`: Bước làm đúng (Render icon **Xanh lá `✓`**).
  * `CALCULATION_ERROR`: Sai tính toán/nhầm dấu (Render icon **Đỏ `✗`** kèm tag "Sai tính toán").
  * `LOGIC_ERROR`: Sai bản chất kiến thức/ngộ nhận (Render icon **Đỏ `✗`** kèm tag "Sai logic").
  * `CONSEQUENTIAL_ERROR`: Lỗi hệ quả dây chuyền do bước trước sai, nhưng công thức bước này hợp lệ (Render icon **Vàng cam `⚠`** kèm tag "Sai dây chuyền - Châm chước").
  * `SKIPPED`: Bỏ sót bước bắt buộc (Render icon **Xám `⊘`** kèm tag "Thiếu bước").
* **`review_status`**:
  * `LOW_RISK_READY_FOR_QUICK_APPROVAL`: AI rất tự tin, bài làm chuẩn 100% (Badge Xanh).
  * `MEDIUM_RISK_REVIEW_RECOMMENDED`: Có lỗi sai/thiếu bước, giáo viên nên liếc qua xem lại (Badge Vàng).
  * `HIGH_RISK_MANDATORY_REVIEW`: Tranh chấp, chữ quá mờ hoặc phương pháp lạ (Badge Đỏ).

---

## 3. Chi Tiết API Contract: Action 2 (Chấm Toàn Bộ Câu Tự Luận Trong 1 Bài Thi)

### `POST /api/v1/essay-grading/evaluate-submission-questions`

### 3.1. Request Payload (Backend C# ➔ AI Services)

```json
{
  "submission_id": "SUB_NGUYEN_VAN_A_001",
  "questions": [
    {
      "submission_id": "SUB_NGUYEN_VAN_A_001",
      "question_id": "Q_01",
      "raw_problem": "Giải phương trình $x^2 - 5x + 6 = 0$.",
      "max_score": 1.0,
      "student_answer_text": "Delta = 1 => x1 = 3, x2 = 2"
    },
    {
      "submission_id": "SUB_NGUYEN_VAN_A_001",
      "question_id": "Q_02",
      "raw_problem": "Tìm m để hàm số đạt cực đại tại x = 1...",
      "max_score": 2.0,
      "student_answer_text": "y' = 3x^2 - 6mx + 3(m^2-1)..."
    }
  ]
}
```

### 3.2. Response Payload (AI Services ➔ Backend C# ➔ Frontend UI)

```json
{
  "status": "success",
  "submission_id": "SUB_NGUYEN_VAN_A_001",
  "total_questions": 2,
  "results": [
    {
      "question_id": "Q_01",
      "max_possible_score": 1.0,
      "suggested_score": 1.0,
      "review_status": "LOW_RISK_READY_FOR_QUICK_APPROVAL",
      "step_evaluations": [...]
    },
    {
      "question_id": "Q_02",
      "max_possible_score": 2.0,
      "suggested_score": 1.33,
      "review_status": "MEDIUM_RISK_REVIEW_RECOMMENDED",
      "step_evaluations": [...]
    }
  ]
}
```

---

## 4. Chi Tiết Message Contract: Action 3 (Chấm Hàng Loạt Qua RabbitMQ)

Khi giáo viên bấm **`[ ⚡ AI Chấm Trước Cả Lớp ]`**, Backend C# đẩy các message vào RabbitMQ Exchange:

* **Exchange:** `ai.events`
* **Routing Key:** `ai.essay-grading.requested`

### Payload Message (RabbitMQ):
```json
{
  "schema_version": 1,
  "message_id": "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
  "job_id": "6ba7b811-9dad-11d1-80b4-00c04fd430c8",
  "job_type": "ai.essay.grading",
  "submission_id": "SUB_NGUYEN_VAN_A_001",
  "question_id": "Q_HAMSO_04",
  "subject": "Toán",
  "grade": 12,
  "max_possible_score": 2.0,
  "question_text": "Tìm tham số m để hàm số...",
  "student_work": {
    "submission_id": "SUB_NGUYEN_VAN_A_001",
    "question_id": "Q_HAMSO_04",
    "overall_ocr_confidence": 0.98,
    "steps": [
      {
        "step_index": 1,
        "raw_text": "y' = 3x^2 - 6mx + 3(m^2-1)",
        "latex_content": "y' = 3x^2 - 6mx + 3(m^2-1)",
        "confidence": 1.0
      }
    ]
  }
}
```

---

## 5. Thiết Kế Cơ Sở Dữ Liệu Phía Backend C# (Entity: `StudentAnswer`)

Bảng `StudentAnswers` trong PostgreSQL được thiết kế tinh gọn, trực quan, phân định rõ ràng giữa **kết quả chính thức** và **gợi ý từ AI**:

```sql
-- Cấu trúc các trường trong bảng StudentAnswers
ALTER TABLE "StudentAnswers"
  -- 1. Kết quả chính thức (Học sinh đọc / Giáo viên chốt)
  ADD COLUMN "Score" NUMERIC(4, 2) NULL,                        -- Điểm chính thức của câu hỏi
  ADD COLUMN "Feedback" TEXT NULL,                              -- Lời phê chính thức của giáo viên

  -- 2. Gợi ý từ AI (để hiển thị đối soát & hỗ trợ trên UI giáo viên)
  ADD COLUMN "AiSuggestedScore" NUMERIC(4, 2) NULL,             -- Điểm do AI đề xuất (ví dụ: 1.33)
  ADD COLUMN "AiFeedbackJson" JSONB NULL,                       -- Chi tiết từng bước (step_evaluations, evidence, deduction)

  -- 3. Metadata kiểm soát vòng đời chấm điểm
  ADD COLUMN "GradingStatus" VARCHAR(50) DEFAULT 'UNGRADED',   -- UNGRADED -> AI_SUGGESTED -> TEACHER_CONFIRMED
  ADD COLUMN "GradedBy" VARCHAR(50) NULL;                      -- TEACHER_MANUAL | AI_ASSISTED_APPROVED | AI_OVERRIDDEN
```

### Chi tiết Enums trong Backend C# (`TuteClass.Domain.Enums`):

```csharp
public enum GradingStatus
{
    UNGRADED,           // Chưa chấm
    AI_SUGGESTED,       // Đã có gợi ý từ AI, đang chờ giáo viên duyệt
    TEACHER_CONFIRMED   // Giáo viên đã duyệt hoặc tự chấm xong
}

public enum GradedBy
{
    TEACHER_MANUAL,        // Giáo viên tự chấm thủ công hoàn toàn
    AI_ASSISTED_APPROVED,  // Giáo viên đồng ý với điểm gợi ý của AI
    AI_OVERRIDDEN          // Giáo viên chỉnh sửa lại điểm sau khi AI gợi ý
}
```

---

## 6. Hướng Dẫn Tương Tác UI/UX Cho Frontend Web (Frontend Checklist)

```text
┌────────────────────────────────────────────────────────────────────────────────────────┐
│ MÀN HÌNH CHẤM BÀI HỌC SINH (Student Grading View)                                      │
├────────────────────────────────────────────────────────────────────────────────────────┤
│ [ Câu 4: Tự luận (Max: 2.0đ) ]                                                         │
│                                                                                        │
│ Bài làm: y' = 3x^2 - 6mx + 3(m^2-1)                                                    │
│          y'(1) = 0 <=> m = 0 hoặc m = 2                                                │
│                                                                                        │
│ Điểm: [  1.33  ] / 2.0đ            [ 🪄 Nhờ AI soi câu này ]  (Nút bấm)               │
│                                                                                        │
│ ┌─ AI ASSISTANT PANEL (Hiển thị khi AI trả về kết quả) ──────────────────────────────┐ │
│ │ • Điểm đề xuất: 1.33 / 2.0đ  (Phương pháp: Đạo hàm cấp 1 & 2)                      │ │
│ │                                                                                    │ │
│ │ [✓] Bước 1: Tính đạo hàm y' đúng.                                        (+0.67đ)  │ │
│ │ [✓] Bước 2: Giải ra m = 0, m = 2 đúng.                                   (+0.67đ)  │ │
│ │ [⊘] Bước 3: Thiếu bước thử lại y''(1) < 0 để loại m = 2.                  (-0.67đ)  │ │
│ │                                                                                    │ │
│ │ [ ✔ Áp dụng (Điền 1.33đ & Lời phê) ]     [ ✏️ Tự sửa điểm ]     [ ❓ Tại sao sai? ]│ │
│ └────────────────────────────────────────────────────────────────────────────────────┘ │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

1. **Phím tắt nhanh (Hotkeys):**
   * Bấm `Space` hoặc `Ctrl + Space`: Kích hoạt `[ 🪄 Nhờ AI soi câu này ]`.
   * Bấm `Enter`: Áp dụng điểm AI gợi ý (`1.33đ`) $\rightarrow$ tự động chuyển con trỏ sang câu tiếp theo.
2. **Xử lý Override điểm:**
   * Nếu giáo viên gõ số khác vào ô điểm (ví dụ: gõ `1.5`), hệ thống tự động lưu `TeacherFinalScore = 1.5` và đánh dấu `GradedBy = 'AI_OVERRIDDEN'`.
3. **Hiển thị lỗi và giải thích (Action 2 - Explain Why):**
   * Khi click `[ ❓ Tại sao sai? ]` hoặc rê chuột vào bước bị trừ điểm, tooltip/modal nhỏ bung ra hiển thị trường `evidence` và `feedback` từ AI.
