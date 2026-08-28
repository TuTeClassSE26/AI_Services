# KẾ HOẠCH 2 NGÀY HOÀN THIỆN MVP — EXAM IMPORT + TEACHER REVIEW + STUDENT EXAM FLOW

> Mục tiêu: trong 2 ngày hoàn thiện luồng MVP end-to-end từ **Giáo viên upload PDF/DOCX → AI xử lý → Giáo viên review/verify/publish → Học sinh chọn bài → làm bài → submit → xem kết quả**.

---

# 1. Mục tiêu cuối cùng

Sau 2 ngày, hệ thống cần chạy được luồng:

```mermaid
flowchart LR
    T[Teacher] -->|Upload PDF/DOCX| FE_T[Teacher FE]
    FE_T -->|HTTP Multipart| BE[Backend]
    BE -->|Lưu Original| S3[(S3)]
    BE -->|ExamImportRequested| MQ[(RabbitMQ)]
    MQ --> AI[AI Service]

    AI -->|Download Original| S3
    AI -->|Preview + Result| S3
    AI -->|Progress / Completed / Failed| MQ
    MQ --> BE

    BE -->|Status + Review Data| FE_T
    FE_T -->|Teacher Edit / Verify / Publish| BE

    BE --> EXAM[(Published Exam DB)]

    S[Student] --> FE_S[Student FE]
    FE_S -->|List Published Exams| BE
    BE --> EXAM

    FE_S -->|Start Attempt| BE
    FE_S -->|Save Answers| BE
    FE_S -->|Submit| BE

    BE --> RESULT[(Attempt / Result DB)]
    RESULT --> BE
    BE -->|Score / Result| FE_S
```

---

# 2. Nguyên tắc kiến trúc

## 2.1 Frontend không gọi AI trực tiếp

```text
FE -> BE
BE -> RabbitMQ -> AI
AI -> RabbitMQ -> BE
```

Frontend chỉ giao tiếp với Backend.

---

## 2.2 File lớn đi qua Object Storage

Các dữ liệu lớn:

```text
PDF
DOCX
preview.pdf
page images
result.json
```

được lưu ở Object Storage.

RabbitMQ chỉ truyền:

```text
jobId
documentId
eventId
status
bucket/key
progress
error metadata
```

---

## 2.3 AI output chưa phải Exam chính thức

```text
AI Result
   ↓
REVIEW_REQUIRED
   ↓
Teacher chỉnh sửa
   ↓
VERIFY
   ↓
PUBLISH
   ↓
Published Exam
   ↓
Student
```

Student không được đọc trực tiếp `result.json` của AI.

---

# 3. Phân chia trách nhiệm

| Nhóm | Người chính | Trách nhiệm |
|---|---|---|
| AI | Kiệt, Lâm | Hoàn thiện integration/hardening, worker, event, hỗ trợ BE khi AI ổn |
| BE | Huy | Upload, S3, DB, Outbox, Queue, AI event consumer, review/publish, student attempt |
| FE Teacher | Huân | Upload, progress, preview, review, edit, verify, publish |
| FE Student | Vy | Danh sách bài, start attempt, làm bài, autosave, submit, result |

Kiệt/Lâm sau khi AI integration xanh sẽ chuyển sang hỗ trợ Backend.

---

# 4. PIPELINE CHI TIẾT

## 4.1 Teacher Upload Pipeline

```mermaid
sequenceDiagram
    participant T as Teacher
    participant FE as Teacher FE
    participant BE as Backend
    participant S3 as Object Storage
    participant MQ as RabbitMQ
    participant AI as AI Service

    T->>FE: Chọn PDF/DOCX
    FE->>BE: POST /exam-imports
    BE->>BE: Validate file + permission
    BE->>BE: Create ImportJob
    BE->>S3: Upload original file
    BE->>BE: Save OutboxMessage
    BE-->>FE: jobId + QUEUED

    BE->>MQ: Publish ExamImportRequested
    MQ->>AI: Deliver command
    AI->>S3: Download original
    AI->>AI: Preview + Extract + Normalize + GPT + Validate
    AI->>S3: Upload preview.pdf/result.json
    AI->>MQ: Completed/Failed event
    MQ->>BE: Consume event
    BE->>BE: Update ImportJob
    FE->>BE: GET job status/result
    BE-->>FE: REVIEW_REQUIRED + data
```

---

## 4.2 Teacher Review Pipeline

```mermaid
flowchart TD
    A[AI Completed] --> B[BE: REVIEW_REQUIRED]
    B --> C[Teacher FE hiển thị Preview + Questions]
    C --> D{Teacher sửa?}
    D -->|Có| E[PATCH question/answer]
    E --> C
    D -->|Không| F[Verify]
    F --> G[BE: VERIFIED]
    G --> H[Publish]
    H --> I[Create Published Exam]
```

---

## 4.3 Student Pipeline

```mermaid
sequenceDiagram
    participant S as Student
    participant FE as Student FE
    participant BE as Backend
    participant DB as Database

    S->>FE: Mở danh sách bài
    FE->>BE: GET /student/exams
    BE->>DB: Query Published Exams
    BE-->>FE: Exam list

    S->>FE: Start
    FE->>BE: POST /exams/{id}/attempts
    BE->>DB: Create attempt
    BE-->>FE: attemptId + questions

    S->>FE: Chọn đáp án
    FE->>BE: PUT answer
    BE->>DB: Upsert answer

    S->>FE: Submit
    FE->>BE: POST /attempts/{id}/submit
    BE->>DB: Lock + Grade + Store Result
    BE-->>FE: Score + Result
```

---

# 5. BACKEND TASKS

# BE-01 — Upload Exam API

**Owner chính:** Huy  
**Ưu tiên:** P0

API:

```http
POST /api/exam-imports
Content-Type: multipart/form-data
```

Input:

```text
file
examName
subjectId
gradeId
```

Backend phải validate:

- extension `.pdf` / `.docx`
- MIME type
- file signature nếu có helper
- file size
- file không rỗng
- teacher permission

Output:

```json
{
  "jobId": "job-123",
  "status": "QUEUED"
}
```

### Definition of Done

- Upload PDF thành công.
- Upload DOCX thành công.
- Invalid file trả 4xx rõ ràng.
- Không gửi file trực tiếp sang AI.

---

# BE-02 — ImportJob Persistence

**Owner:** Huy  
**Ưu tiên:** P0

Tạo entity/table `exam_import_jobs`.

Gợi ý fields:

```text
id
document_id
teacher_id
exam_name

original_file_name
original_bucket
original_key

preview_bucket
preview_key
result_bucket
result_key

status
progress
current_stage

error_code
error_message

created_at
updated_at
completed_at
```

Status tối thiểu:

```text
QUEUED
PROCESSING
REVIEW_REQUIRED
VERIFIED
PUBLISHED
FAILED
```

### Definition of Done

- Có migration.
- Save/load được job.
- Status transition được kiểm soát ở service layer.

---

# BE-03 — Upload Original File lên S3/Object Storage

**Owner:** Huy  
**Ưu tiên:** P0

Flow:

```text
Upload API
   ↓
Create jobId
   ↓
Upload original
   ↓
Save bucket/key vào DB
```

Key nên deterministic.

Ví dụ:

```text
imports/{jobId}/original/source.pdf
imports/{jobId}/original/source.docx
```

### Lưu ý

Original file không bị AI overwrite.

### Definition of Done

- File upload thành công.
- DB lưu đúng bucket/key.
- Không hard-code credential.
- Config qua ENV/Settings.

---

# BE-04 — Outbox Message

**Owner:** Huy + Lâm hỗ trợ  
**Ưu tiên:** P0

Không publish RabbitMQ trực tiếp ngay sau DB save nếu không có đảm bảo consistency.

Transaction:

```text
BEGIN

INSERT ImportJob
INSERT OutboxMessage

COMMIT
```

Outbox worker:

```text
Pending Outbox
   ↓
RabbitMQ
   ↓
mark published
```

### Vì sao cần?

Nếu:

```text
DB save thành công
RabbitMQ publish lỗi
```

thì job không bị mất.

### Definition of Done

- Có table/entity Outbox.
- Publish retry được.
- Không publish duplicate vô hạn.

---

# BE-05 — Publish ExamImportRequested

**Owner:** Huy + Lâm  
**Ưu tiên:** P0

Payload conceptual:

```json
{
  "messageId": "msg-001",
  "correlationId": "job-123",
  "jobId": "job-123",
  "documentId": "doc-123",
  "source": {
    "bucket": "exam-storage",
    "key": "imports/job-123/original/source.docx",
    "contentType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
  }
}
```

RabbitMQ chỉ chứa metadata/reference.

### Definition of Done

- Message đúng contract AI.
- Có correlationId.
- Có publisher confirm nếu infrastructure hiện tại support.

---

# BE-06 — AI Event Consumer

**Owner:** Lâm + Huy  
**Ưu tiên:** P0

Consume:

```text
progress
completed
failed
```

Behavior:

```text
progress
→ update progress/currentStage

completed
→ save previewKey/resultKey
→ status REVIEW_REQUIRED

failed
→ status FAILED
→ save error info
```

### Definition of Done

- Event consumer chạy.
- Không crash khi duplicate event.
- Completed update đúng artifact references.

---

# BE-07 — Idempotent Event Processing

**Owner:** Lâm  
**Ưu tiên:** P0

Có thể dùng table:

```text
processed_events
----------------
event_id
job_id
processed_at
```

Flow:

```text
event arrives
   ↓
eventId exists?
   ├── yes → ACK/ignore
   └── no
        ↓
      process
        ↓
      save eventId
```

### Definition of Done

- Duplicate event không update dữ liệu hai lần.
- Có test duplicate delivery.

---

# BE-08 — Import Status API

**Owner:** Huy  
**Ưu tiên:** P0

```http
GET /api/exam-imports/{jobId}
```

Response:

```json
{
  "jobId": "job-123",
  "status": "PROCESSING",
  "progress": 60,
  "stage": "FORMULA_EXTRACTION"
}
```

### Definition of Done

Teacher FE polling được trạng thái.

---

# BE-09 — Preview / Result API

**Owner:** Huy  
**Ưu tiên:** P0

API:

```http
GET /api/exam-imports/{jobId}/review
```

Response có thể gồm:

```text
job status
preview URL
questions
review issues
```

Preview có thể:

```text
short-lived presigned URL
```

hoặc proxy qua BE.

### Definition of Done

- Teacher FE lấy được preview.
- Teacher FE lấy được questions/reviewIssues.
- Permission teacher được enforce.

---

# BE-10 — Teacher Correction

**Owner:** Kiệt + Huy  
**Ưu tiên:** P0

API conceptual:

```http
PATCH /api/exam-imports/{jobId}/questions/{questionId}
```

Cho phép sửa:

```text
question content
choice content
correct answer
formula content
```

Không sửa raw AI artifacts trên S3.

Nên lưu correction ở DB.

### Definition of Done

- Edit được question.
- Reload vẫn thấy dữ liệu đã sửa.
- Teacher không sửa job của người khác.

---

# BE-11 — Verify Import

**Owner:** Huy  
**Ưu tiên:** P0

```http
POST /api/exam-imports/{jobId}/verify
```

State:

```text
REVIEW_REQUIRED
   ↓
VERIFIED
```

Không verify nếu:

```text
FAILED
PROCESSING
QUEUED
```

### Definition of Done

- State transition đúng.
- Có authorization.

---

# BE-12 — Publish Exam

**Owner:** Huy + Kiệt  
**Ưu tiên:** P0

Convert:

```text
Verified Import
    ↓
Exam
Question
Choice
CorrectAnswer
```

Published data phải là domain data chính thức.

Không để Student đọc `ExamImportResult` trực tiếp.

### Definition of Done

- Publish tạo Exam.
- Question/Choice được persist.
- Publish idempotent hoặc chặn duplicate.
- Exam có status PUBLISHED.

---

# BE-13 — Student Exam List

**Owner:** Kiệt hoặc Huy  
**Ưu tiên:** P0

```http
GET /api/student/exams
```

Chỉ trả:

```text
PUBLISHED exams
student có quyền truy cập
đang trong thời gian cho phép
```

Response:

```json
[
  {
    "examId": "exam-1",
    "name": "Toán Chương 1",
    "questionCount": 30,
    "durationMinutes": 45
  }
]
```

---

# BE-14 — Start Attempt

**Owner:** Kiệt/Huy  
**Ưu tiên:** P0

```http
POST /api/student/exams/{examId}/attempts
```

Tạo:

```text
exam_attempts
-------------
id
exam_id
student_id
started_at
expires_at
submitted_at
status
score
```

### Quan trọng

Student response không chứa:

```text
correctAnswer
answerKey
ReviewIssue
AI confidence
teacher notes
```

---

# BE-15 — Save Student Answer

**Owner:** Kiệt/Huy  
**Ưu tiên:** P0

```http
PUT /api/student/attempts/{attemptId}/answers/{questionId}
```

DB:

```text
student_answers
---------------
attempt_id
question_id
selected_choice_id
answered_at
```

Nên upsert theo:

```text
attempt_id + question_id
```

---

# BE-16 — Submit Attempt

**Owner:** Huy/Kiệt  
**Ưu tiên:** P0

```http
POST /api/student/attempts/{attemptId}/submit
```

Flow:

```text
validate attempt
   ↓
lock attempt
   ↓
mark submitted
   ↓
grade
   ↓
save result
```

Submit phải idempotent.

---

# BE-17 — Auto Grade MCQ

**Owner:** Kiệt  
**Ưu tiên:** P0

```text
StudentAnswers
    ↓
CorrectAnswers
    ↓
Compare
    ↓
CorrectCount
    ↓
Score
```

Ví dụ:

```text
27 / 30 * 10 = 9.0
```

---

# BE-18 — Student Result API

**Owner:** Huy/Kiệt  
**Ưu tiên:** P0

```http
GET /api/student/attempts/{attemptId}/result
```

Trả:

```text
score
correctCount
wrongCount
duration
status
```

---

# 6. AI TASKS

5 ngày AI core coi như đã hoàn tất.

Hai ngày tiếp theo AI chỉ tập trung:

```text
integration
hardening
runtime
queue
golden fixture
bug fixing
support BE
```

---

# AI-01 — Real Worker Composition

**Owner:** Lâm  
**Ưu tiên:** P0

Verify production composition sử dụng adapter thật:

```text
SourceLoader
PreviewGenerator
DocumentExtractor
FormulaExtractor
Normalizer
RiskEvaluator
StructureResolver
PostValidator
ArtifactStore
```

Không còn fake adapter trong production runtime.

### Definition of Done

- Worker start được.
- Không lỗi DI/composition.
- Có integration test.

---

# AI-02 — RabbitMQ E2E

**Owner:** Lâm  
**Ưu tiên:** P0

Test:

```text
BE-like command
   ↓
RabbitMQ
   ↓
AI worker
   ↓
completed event
```

Nếu chưa có RabbitMQ thật, có thể containerized integration.

### Definition of Done

- Command consume được.
- ACK đúng thời điểm.
- Completed event publish được.

---

# AI-03 — Retry / DLQ Hardening

**Owner:** Lâm  
**Ưu tiên:** P0

Verify:

```text
RetryableJobError
→ retry

PermanentJobError
→ DLQ

exhausted retry
→ failed event + DLQ
```

---

# AI-04 — DOCX/Azure/OMML Integration Hardening

**Owner:** Kiệt  
**Ưu tiên:** P0

Kiểm:

```text
DOCX
 ├─ OOXML / OMML
 └─ preview.pdf → Azure
```

Merge:

```text
Azure = layout/bbox
OMML = formula content
Pix2Tex = formula image fallback
```

Ưu tiên fix:

```text
formula matching lệch khi Azure miss region
candidate priority
unmatched OMML
page/bbox correctness
```

---

# AI-05 — Golden Fixtures

**Owner:** Kiệt  
**Ưu tiên:** P0

Có tối thiểu:

```text
1 PDF
1 DOCX
1 formula-heavy fixture
1 conflict fixture
```

Expected output phải đủ ổn định để regression test.

---

# AI-06 — Completed Artifact Verification

**Owner:** Kiệt + Lâm  
**Ưu tiên:** P0

Verify:

```text
preview.pdf valid
page images valid
result.json parse bằng ExamImportResult
artifact refs đúng
```

---

# AI-07 — Integration Support cho BE

**Owner:** Kiệt + Lâm  
**Ưu tiên:** P1

Sau khi AI core xanh:

- hỗ trợ BE message contract
- hỗ trợ event contract
- hỗ trợ result mapping
- hỗ trợ debug queue
- hỗ trợ mapping `ExamImportResult → Exam`

Không mở thêm feature AI lớn trong 2 ngày này.

---

# 7. FRONTEND TASKS

# FE-TEACHER

## FE-T01 — Upload Screen

**Owner:** Huân  
**Ưu tiên:** P0

UI:

```text
Import Exam

[ Drop PDF/DOCX here ]

Exam Name
Subject
Grade

[ Upload & Analyze ]
```

Requirements:

- client-side file type check
- file size message
- loading state
- error toast

---

## FE-T02 — Processing Screen

**Owner:** Huân  
**Ưu tiên:** P0

Hiển thị:

```text
Upload                ✓
Queued                ✓
Creating preview      ✓
Extracting            ⟳
AI processing         ○
Final validation      ○
```

Có thể polling:

```http
GET /api/exam-imports/{jobId}
```

Không gọi AI trực tiếp.

---

## FE-T03 — Review Screen

**Owner:** Huân  
**Ưu tiên:** P0

Layout:

```text
+-----------------------+-------------------------+
|                       | Question 1              |
|     PDF Preview       |                         |
|                       | content                 |
|     [BBox Overlay]    | choices                 |
|                       |                         |
|                       | Review Issue            |
+-----------------------+-------------------------+
```

---

## FE-T04 — BBox Highlight

**Owner:** Huân  
**Ưu tiên:** P0

FE nhận:

```text
pageNumber
bbox normalized 0..1
```

Overlay phải scale theo kích thước preview hiện tại.

---

## FE-T05 — Question Edit

**Owner:** Huân  
**Ưu tiên:** P0

Teacher sửa:

```text
question text
choices
correct answer
```

Save qua Backend.

---

## FE-T06 — Verify

**Owner:** Huân  
**Ưu tiên:** P0

Button:

```text
[ Verify Exam ]
```

Chỉ enable khi status:

```text
REVIEW_REQUIRED
```

---

## FE-T07 — Publish

**Owner:** Huân  
**Ưu tiên:** P0

Button:

```text
[ Publish ]
```

Chỉ enable khi:

```text
VERIFIED
```

---

# FE-STUDENT

## FE-S01 — Exam List

**Owner:** Vy  
**Ưu tiên:** P0

UI:

```text
Bài thi của bạn

Toán 10 - Chương 1
30 câu • 45 phút

[ Bắt đầu ]
```

Status:

```text
Available
Upcoming
Completed
Expired
```

---

## FE-S02 — Exam Detail / Start

**Owner:** Vy  
**Ưu tiên:** P0

Hiển thị:

```text
exam name
duration
question count
start/end time
```

Button:

```text
[ Start Exam ]
```

---

## FE-S03 — Attempt Screen

**Owner:** Vy  
**Ưu tiên:** P0

UI:

```text
Question 7 / 30               32:15

Question content

○ A
○ B
○ C
○ D

[Previous] [Flag] [Next]
```

---

## FE-S04 — Autosave Answer

**Owner:** Vy  
**Ưu tiên:** P0

Khi Student chọn answer:

```text
PUT answer
```

Không đợi đến cuối bài mới save.

---

## FE-S05 — Timer

**Owner:** Vy  
**Ưu tiên:** P0

Timer dựa trên `expiresAt` từ Backend.

Không chỉ dựa vào local countdown.

---

## FE-S06 — Submit

**Owner:** Vy  
**Ưu tiên:** P0

Confirm:

```text
Bạn có chắc muốn nộp bài?
```

Disable double-submit.

---

## FE-S07 — Result Screen

**Owner:** Vy  
**Ưu tiên:** P0

Hiển thị:

```text
Score
Correct
Wrong
Duration
Status
```

---

# 8. KẾ HOẠCH 2 NGÀY

# DAY 1 — NỐI TEACHER → AI → BE

## Mục tiêu cuối ngày

```text
Teacher upload PDF/DOCX
   ↓
BE save DB + S3
   ↓
RabbitMQ
   ↓
AI xử lý
   ↓
completed event
   ↓
BE nhận được
   ↓
status = REVIEW_REQUIRED
```

---

## Huy — Day 1

Buổi sáng:

```text
BE-01 Upload API
BE-02 ImportJob
BE-03 S3 Upload
```

Buổi chiều:

```text
BE-04 Outbox
BE-05 RabbitMQ Command
BE-08 Job Status API
```

Cuối ngày hỗ trợ:

```text
BE-06 AI Event Consumer
```

---

## Lâm — Day 1

Buổi sáng:

```text
AI-01 Real Worker Composition
AI-02 RabbitMQ E2E
```

Buổi chiều:

```text
AI-03 Retry/DLQ
BE-06 AI Event Consumer support
BE-07 Idempotent Event Processing
```

---

## Kiệt — Day 1

Buổi sáng:

```text
AI-04 DOCX/Azure/OMML integration
```

Buổi chiều:

```text
AI-05 Golden fixtures
AI-06 Result verification
```

Nếu AI xanh sớm:

```text
support BE result mapping
```

---

## Huân — Day 1

```text
FE-T01 Upload
FE-T02 Processing
FE-T03 Review layout skeleton
```

Dùng mock API trước nếu BE chưa xong.

Cuối ngày chuyển sang API thật.

---

## Vy — Day 1

Không chờ Published Exam backend.

Làm bằng mock data:

```text
FE-S01 Exam List
FE-S02 Exam Detail
FE-S03 Attempt Screen
FE-S05 Timer
```

---

## DAY 1 GATE

Phải đạt:

```text
[ ] Teacher upload file thật
[ ] BE lưu original
[ ] ImportJob tồn tại
[ ] RabbitMQ command được publish
[ ] AI nhận command
[ ] AI tạo preview/result
[ ] AI publish completed
[ ] BE consume completed
[ ] Job chuyển REVIEW_REQUIRED
[ ] Teacher FE thấy progress
```

---

# DAY 2 — REVIEW → PUBLISH → STUDENT

## Mục tiêu cuối ngày

```text
Teacher review
   ↓
edit
   ↓
verify
   ↓
publish
   ↓
Student thấy exam
   ↓
start attempt
   ↓
answer
   ↓
submit
   ↓
score
```

---

## Huy — Day 2

Buổi sáng:

```text
BE-09 Preview/Review API
BE-10 Teacher Correction
BE-11 Verify
BE-12 Publish
```

Buổi chiều:

```text
BE-13 Student Exam List
BE-14 Start Attempt
BE-15 Save Answer
BE-16 Submit
BE-18 Result API
```

---

## Kiệt — Day 2

Nếu AI đã xanh:

```text
support BE-10 correction mapping
support BE-12 ExamImportResult → Exam
implement BE-17 Auto Grade
support Student exam DTO
```

Nếu AI chưa xanh:

```text
fix integration blocker trước
```

---

## Lâm — Day 2

Nếu AI đã xanh:

```text
hardening Outbox
hardening Event Consumer
Inbox/idempotency
queue/error handling
integration debugging
```

Sau đó hỗ trợ BE student flow nếu còn thời gian.

---

## Huân — Day 2

```text
FE-T03 Review hoàn thiện
FE-T04 BBox
FE-T05 Edit
FE-T06 Verify
FE-T07 Publish
```

Chuyển mock → API thật.

---

## Vy — Day 2

```text
FE-S04 Autosave
FE-S06 Submit
FE-S07 Result
```

Nối toàn bộ mock sang API thật.

---

# DAY 2 GATE

Phải đạt:

```text
[ ] Teacher thấy preview
[ ] Teacher thấy questions
[ ] BBox highlight hoạt động
[ ] Teacher sửa question
[ ] Verify hoạt động
[ ] Publish tạo Published Exam

[ ] Student thấy Published Exam
[ ] Start Attempt thành công
[ ] Student chọn answer
[ ] Answer autosave
[ ] Submit idempotent
[ ] Auto grading MCQ
[ ] Student xem result
```

---

# 9. PRIORITY — PHẢI XONG TRƯỚC

Nếu 2 ngày bị thiếu thời gian, ưu tiên đúng thứ tự:

```text
P0.1 Teacher Upload
P0.2 BE → S3
P0.3 BE → RabbitMQ
P0.4 AI → RabbitMQ → BE
P0.5 Teacher Review
P0.6 Verify
P0.7 Publish
P0.8 Student List
P0.9 Start Attempt
P0.10 Save Answer
P0.11 Submit
P0.12 Auto Grade
P0.13 Result
```

Các phần có thể đơn giản hóa:

```text
WebSocket → dùng polling
advanced analytics → bỏ
essay grading → bỏ
anti-cheat → bỏ
leaderboard → bỏ
random question → bỏ
multi-attempt policy phức tạp → bỏ
```

---

# 10. API CHECKLIST

## Teacher

```text
POST   /api/exam-imports
GET    /api/exam-imports/{jobId}
GET    /api/exam-imports/{jobId}/review
PATCH  /api/exam-imports/{jobId}/questions/{questionId}
POST   /api/exam-imports/{jobId}/verify
POST   /api/exam-imports/{jobId}/publish
```

## Student

```text
GET    /api/student/exams
GET    /api/student/exams/{examId}
POST   /api/student/exams/{examId}/attempts
GET    /api/student/attempts/{attemptId}
PUT    /api/student/attempts/{attemptId}/answers/{questionId}
POST   /api/student/attempts/{attemptId}/submit
GET    /api/student/attempts/{attemptId}/result
```

---

# 11. DATABASE CHECKLIST

Tối thiểu:

```text
exam_import_jobs
outbox_messages
processed_events

exams
questions
question_choices

exam_attempts
student_answers
```

Nếu hệ thống đã có Exam/Question domain thì reuse, không tạo duplicate entity.

---

# 12. ENV / CONFIG CHECKLIST

Deployment-specific config phải nằm trong ENV/Settings:

```text
S3 bucket
S3 region
S3 endpoint
RabbitMQ URL
RabbitMQ exchange/queue
max upload size
presigned URL TTL
AI import queue names
retry count
```

Không hard-code credential.

---

# 13. END-TO-END TEST CASE CUỐI

Test tối thiểu cuối ngày 2:

## Case 1 — PDF

```text
Teacher
→ upload sample.pdf
→ AI completed
→ Teacher review
→ Teacher verify
→ Publish
→ Student sees exam
→ Student start
→ answers
→ submit
→ score returned
```

## Case 2 — DOCX

```text
Teacher
→ upload sample.docx
→ LibreOffice preview
→ OMML/Azure extraction
→ Teacher review
→ Publish
→ Student attempt
→ submit
→ result
```

## Case 3 — AI Failure

```text
Teacher upload corrupt file
→ AI failed
→ BE status FAILED
→ Teacher FE shows error
```

## Case 4 — Duplicate Event

```text
Completed event delivered twice
→ BE processes once
```

## Case 5 — Double Submit

```text
Student clicks submit twice
→ only one final result
```

---

# 14. DEFINITION OF DONE TOÀN BỘ MVP

Chỉ coi 2 ngày hoàn tất khi:

```text
Teacher:
✅ upload PDF/DOCX
✅ xem processing
✅ xem preview
✅ review AI output
✅ edit
✅ verify
✅ publish

AI:
✅ nhận command thật
✅ process PDF/DOCX
✅ lưu artifacts
✅ publish event
✅ retry/failure hoạt động

Backend:
✅ S3
✅ DB
✅ Outbox
✅ RabbitMQ
✅ event consumer
✅ review workflow
✅ publish
✅ attempt
✅ grading

Student:
✅ thấy bài published
✅ start
✅ làm bài
✅ autosave
✅ submit
✅ xem result
```

---

# 15. CÂU NHỚ NHANH CHO CẢ TEAM

```text
Teacher upload file
        ↓
Backend giữ quyền điều phối
        ↓
AI chỉ tạo Draft
        ↓
Teacher xác nhận Draft
        ↓
Backend Publish thành Exam chính thức
        ↓
Student chỉ làm Published Exam
```

Và:

```text
FE không gọi AI trực tiếp.
RabbitMQ không chứa file lớn.
Student không được nhận correctAnswer trước submit.
AI result không tự động publish.
```

---

# 16. MỤC TIÊU DEMO SAU 2 NGÀY

Demo chỉ cần một luồng xuyên suốt:

```text
1. Login Teacher
2. Upload DOCX/PDF
3. Processing
4. AI completed
5. Preview + extracted questions
6. Teacher sửa một câu
7. Verify
8. Publish
9. Login Student
10. Chọn bài vừa publish
11. Làm vài câu
12. Submit
13. Xem điểm
```

Nếu luồng này chạy ổn thì MVP đã có giá trị trình diễn end-to-end.
