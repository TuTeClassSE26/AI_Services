  # Content Processing — chuẩn hoá bài làm / lời giải mẫu

  Tài liệu contract cho Backend, Frontend và AI Grading (Lâm). Khi tài liệu
  khác code, **Pydantic trong** `app/schemas/content_processing.py` **thắng**.

  Content Processing **không chấm điểm**. Nó chuẩn hoá `text + attachments` thành
  `processed.json` trên S3 để AI Grading đọc. OCR (Mathpix) chỉ là một bước trong
  processor, không phải tên service.

  Luồng đáp án giáo viên độc lập với bài nộp dùng API nội bộ
  `POST /api/v1/essay-grading/extract-teacher-reference`, tái sử dụng cùng processor
  nhưng lưu `teacher-reference.json` và không yêu cầu `attemptId`/`studentAnswer`.
  Xem [contract trích xuất đáp án và tạo barem](ESSAY_GRADING_RUBRIC_FRONTEND_BACKEND_CONTRACT.md#ai-teacher-reference-extraction-and-rubric-inputs-2026-10-04)
  cho phiên bản nguồn, trạng thái OCR một phần và trách nhiệm duyệt/lưu của Backend.

  VIP / gói cước: Backend quyết định có hiện nút “Nhờ AI chấm” hay không. AI
  Services nhận job thì chạy, không kiểm tra gói.

  ## 1. Mục tiêu

  Cấp câu trả lời (học sinh hoặc lời giải mẫu GV) **không** phải dãy xen kẽ
  `text → image → PDF`. Shape là:

  ```text
  Answer
  ├── text                  # giữ nguyên, không OCR
  └── attachments[]         # thứ tự giữa các file (orderIndex)
        ├── image           # Mathpix /v3/text → page mmd + cropped figures
        └── pdf/docx        # Mathpix /v3/pdf → .mmd + figures (không lines.json)
  ```

  Sequence cần bảo toàn là **bên trong từng attachment**, cùng shape `mmd` + `figures[]`:

  - Ảnh: Mathpix field `text` (markdown cả trang). `line_data` chỉ dùng trong worker
    để crop `diagram`/`chart`; **không** serialize polygon / từng dòng.
  - PDF/DOCX: thứ tự trong `.mmd` (`text → figure → table → …`)

  Không flatten OCR cả bài thành một string rồi list diagram rời. Không đưa
  `line_data` ra `processed.json`.

  ## 2. Luồng production

  ```text
  GV chấm bài → nút "Nhờ AI chấm"
    → BE (VIP/nút, quyền, upload originals nếu chưa có)
    → S3 originals (key do BE chọn; AI không ghi đè)
    → RabbitMQ content.process.requested.v1
    → AI worker
    → Mathpix từng attachment
    → S3 content/{jobId}/processed.json + crops/figures
    → RabbitMQ content.process.completed.v1
    → Lâm đọc processed.json trên S3
  ```

  RabbitMQ **không** mang bytes file. Chỉ metadata + `ObjectStorageReference`.

  Job có thể được giao lại. Side effect idempotent theo `jobId` (cùng key S3).

  ## 3. Ranh giới

  ### Backend

  - Nút “Nhờ AI chấm” (sau này: chỉ VIP). Không gọi Mathpix từ BE.
  - Validate MIME, kích thước, quyền GV chấm đúng bài.
  - Upload original ảnh/PDF lên S3 **trước** khi publish command (hoặc dùng key đã có).
  - Publish `content.process.requested.v1` bằng outbox.
  - Consume `completed` / `failed` theo `eventId`, lưu pointer `processed.json`.
  - Không flatten processed content thành một string OCR.

  ### Frontend

  - Nút trên màn chấm bài; không gọi AI Services HTTP.
  - Không phụ thuộc schema Mathpix (`line_data`, `cnt`).
  - Debug viewer HTTP trên AI Services **không** phải API production.

  ### AI Services

  - Consume command, tải attachment từ S3, gọi Mathpix, crop diagram từ **ảnh gốc**.
  - Ghi `processed.json` + crops/figures. Không xóa original.
  - Fail từng attachment (`ocrFailed`) không fail cả job.
  - Fail cả job chỉ khi payload invalid, S3 hạ tầng down, hoặc lỗi không gắn được một file.

  ### Lâm (AI Grading)

  - Đọc `processed.json` trên S3 (event `processed.key`).
  - Walk `student` / `teacher` → `text` rồi `attachments[]` theo `orderIndex`.
  - Trong từng attachment: đọc `mmd` và resolve `figures[]` theo filename.
  - **Không** nhận `blocks[]`, polygon, hay một OCR string của cả bài.
  - Debug: bật `CONTENT_PROCESSING_DEBUG=true`, mở
    `GET /api/v1/content-processing/viewer`.

  ## 4. RabbitMQ

  | Thành phần | Tên |
  |---|---|
  | Command exchange | `tuteclass.ai.commands` |
  | Event exchange | `tuteclass.ai.events` |
  | Retry exchange | `tuteclass.ai.retry` |
  | Dead-letter | `tuteclass.ai.dead-letter` |
  | Queue | `ai.content-process.v1` |
  | Retry queue | `ai.content-process.retry.v1` |

  **Không** dùng queue `ai.exam-import.v1`.

  | Hướng | Routing key | Model |
  |---|---|---|
  | BE → AI | `content.process.requested.v1` | `ContentProcessRequested` |
  | AI → BE | `content.process.completed.v1` | `ContentProcessCompleted` |
  | AI → BE | `content.process.failed.v1` | `ContentProcessFailed` |

  JSON camelCase (giống exam-import). `jobType`: `ai.content.process`.

  ### Command

  ```json
  {
    "schemaVersion": 1,
    "messageId": "50e73853-d1c7-4970-b6a3-83fdd8f725e5",
    "jobId": "8a91f905-483f-4245-89a8-571304ff8b44",
    "jobType": "ai.content.process",
    "correlationId": "trace-or-request-id",
    "requestedAt": "2026-09-14T08:00:00Z",
    "assignmentId": "11111111-1111-1111-1111-111111111111",
    "questionId": "22222222-2222-2222-2222-222222222222",
    "attemptId": "33333333-3333-3333-3333-333333333333",
    "studentAnswer": {
      "text": "Ta có AB = AC nên tam giác ABC cân.",
      "attachments": [
        {
          "attachmentId": "44444444-4444-4444-4444-444444444444",
          "orderIndex": 0,
          "kind": "image",
          "fileName": "page1.jpg",
          "contentType": "image/jpeg",
          "source": { "key": "submissions/attempt/q1/page1.jpg" }
        },
        {
          "attachmentId": "55555555-5555-5555-5555-555555555555",
          "orderIndex": 1,
          "kind": "pdf",
          "fileName": "baolam.pdf",
          "contentType": "application/pdf",
          "source": { "key": "submissions/attempt/q1/baolam.pdf" }
        }
      ]
    },
    "teacherReference": {
      "text": "Đáp án mẫu: chứng minh tam giác cân rồi tính diện tích.",
      "attachments": []
    }
  }
  ```

  `teacherReference` optional. Một job xử lý cả bài HS và barem (nếu có) vì nút chấm cần cả hai.

  `kind`: `image` | `pdf` | `docx`.

  ### Completed

  Job **completed** cả khi một số attachment `ocrFailed`.

  ```json
  {
    "schemaVersion": 1,
    "eventId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
    "jobId": "8a91f905-483f-4245-89a8-571304ff8b44",
    "assignmentId": "11111111-1111-1111-1111-111111111111",
    "questionId": "22222222-2222-2222-2222-222222222222",
    "attemptId": "33333333-3333-3333-3333-333333333333",
    "processed": {
      "key": "content/8a91f905-483f-4245-89a8-571304ff8b44/processed.json",
      "contentType": "application/json"
    },
    "attachmentSummaries": [
      {
        "attachmentId": "44444444-4444-4444-4444-444444444444",
        "role": "student",
        "status": "ready"
      },
      {
        "attachmentId": "55555555-5555-5555-5555-555555555555",
        "role": "student",
        "status": "ocrFailed"
      }
    ]
  }
  ```

  ### Failed

  Chỉ khi job không chạy được (schema, S3 down, lỗi hạ tầng). Không dùng khi một ảnh Mathpix timeout.

  ## 5. S3

  Prefix **`content/`**. Không ghi vào `imports/`.

  ```text
  content/{jobId}/processed.json
  content/{jobId}/student/{attachmentId}/crops/{diagramId}.png
  content/{jobId}/student/{attachmentId}/figures/{filename}
  content/{jobId}/teacher/{attachmentId}/crops/{diagramId}.png
  content/{jobId}/teacher/{attachmentId}/figures/{filename}
  ```

  Originals giữ nguyên key BE gửi. AI chỉ đọc.

  ## 6. `processed.json`

  ```text
  ProcessedContent
    schemaVersion: 1
    jobId, assignmentId, questionId, attemptId
    student: ProcessedAnswer
    teacher: ProcessedAnswer | null

  ProcessedAnswer
    text: string
    attachments: ProcessedAttachment[]

  ProcessedFileAttachment    kind=image|pdf|docx
    attachmentId, orderIndex, status (ready|ocrFailed)
    original, fileName, contentType
    mmd?                       # markdown cả trang / cả file
    figures[{ filename, file }]
    confidence?                # image OCR only
    errorCode?, errorMessage?
  ```

  Ảnh: `mmd` = Mathpix `/v3/text` field `text` (fallback `latex_styled`), cộng
  `![](diagram_NN.png)` cho mỗi crop nếu chưa có trong body. Crop lấy AABB từ
  `line_data` type `diagram`/`chart` trên **ảnh gốc**; polygon không ghi ra JSON.

  PDF/DOCX: `mmd` + `figures` từ `.mmd` / `.mmd.zip`. Không có `lines.json`.

  `processingVersion`: `content-process-v2`.

  ## 7. Xử lý từng loại

  | Input | Mathpix | Output |
  |---|---|---|
  | `answer.text` | không gọi | copy |
  | `image` | `POST /v3/text`, `include_line_data: true`, formats text + latex | `mmd` + crop `diagram`/`chart` vào `figures[]` |
  | `pdf` / `docx` | `/v3/pdf` → `.mmd` + `.mmd.zip` only | `mmd` + `figures[]` |

  Không diagram → không fail, `figures` rỗng. Crop lỗi → bỏ figure đó, `mmd` vẫn giữ.
  Mathpix lỗi/timeout một file → `status: ocrFailed`, original còn, file khác vẫn xử lý.

  ## 8. Debug (không phải API FE)

  Khi `CONTENT_PROCESSING_DEBUG=true`:

  - `POST /api/v1/content-processing/jobs` — JSON giống command, chạy cùng pipeline (in-process)
  - `GET /api/v1/content-processing/jobs/{jobId}` — `processed.json`
  - `GET /api/v1/content-processing/viewer` — HTML tối giản

  Tắt flag → 404. Production: BE → RabbitMQ.

  ## 9. Việc BE / FE / Lâm làm sau

  - FE: nút “Nhờ AI chấm” trên màn chấm.
  - BE: attachment bài làm HS, persist lời giải mẫu sau publish, outbox, VIP.
  - Lâm: LLM chấm từ `processed.json` (không flatten).
