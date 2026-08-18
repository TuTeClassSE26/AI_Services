# Kế hoạch 5 ngày — AI Exam Import (Huy, Kiệt, Lâm)

## 1. Mục tiêu cuối ngày 5

Hoàn thành riêng phần **AI Service** cho luồng:

```text
RabbitMQ command
  -> tải PDF/DOCX từ S3
  -> tạo canonical preview
  -> extract text/formula/image/table/BBox
  -> normalize DocumentBlock/Candidate
  -> rule risk
  -> GPT resolve question structure
  -> post-validation/ReviewIssue
  -> lưu preview + result lên S3
  -> publish progress/completed/failed event
```

Ngoài phạm vi kế hoạch này:

- Không làm API upload, database, outbox hoặc workflow state của Backend.
- Không làm màn hình highlight/review của Frontend.
- Không làm teacher edit/verify/publish.
- Không hỗ trợ handwriting, PPTX, fine-tune hoặc auto-publish.

AI chỉ cần phát đúng artifact và RabbitMQ event theo contract hiện có.

### Bảng task tổng để đưa lên board

| ID | Owner | Ngày | Task | Dependency bắt buộc | Deliverable |
|---|---|---:|---|---|---|
| AI-H01 | Huy | 1 | S3 source loader + key convention | Contract freeze | `SourceDocument`, unit test |
| AI-H02 | Huy | 2 | PDF/DOCX canonical preview | AI-H01 | `PreviewDocument`, render test |
| AI-H03 | Huy | 3 | Artifact store + worker image dependencies | AI-H01 | Preview/result S3 refs |
| AI-H04 | Huy | 4 | Hỗ trợ integration file thật | AI-H02, AI-H03 | PDF/DOCX preview thật |
| AI-H05 | Huy | 5 | Storage/conversion hardening | AI-H04 | Timeout, cleanup, idempotency xanh |
| AI-K01 | Kiệt | 1 | Azure Layout adapter | Contract freeze, fake preview | `RawExtraction` cho PDF |
| AI-K02 | Kiệt | 2 | OOXML/OMML extractor | Contract freeze, source fixture | DOCX extraction + LaTeX candidate |
| AI-K03 | Kiệt | 3 | Pix2Tex + normalizer | AI-K01, AI-K02 | `DocumentBlock[]` |
| AI-K04 | Kiệt | 4 | BBox/candidate integration | AI-H04, AI-K03 | Golden extraction output |
| AI-K05 | Kiệt | 5 | Extraction/formula hardening | AI-K04 | Provider timeout/error tests xanh |
| AI-L01 | Lâm | 1 | Rule risk evaluator | Contract freeze, block fixture | `ReviewIssue[]` |
| AI-L02 | Lâm | 2 | GPT structure resolver | Block fixture | `StructuredQuestion[]` |
| AI-L03 | Lâm | 3 | Post-validator + composition skeleton | AI-L01, AI-L02 | Pipeline chạy bằng fake adapters |
| AI-L04 | Lâm | 4 | Compose adapter thật + RabbitMQ integration | AI-H04, AI-K04, AI-L03 | Command -> completed event |
| AI-L05 | Lâm | 5 | Retry/DLQ/E2E hardening và release gate | AI-L04 | Test suite + smoke test xanh |

Các dependency ghi `fake preview`, `source fixture` hoặc `block fixture` không
phải dependency vào branch của người khác; fixture phải được tạo ngay ngày 1 để
task đó chạy độc lập.

## 2. Pipeline ownership của cả ba thành viên

```mermaid
flowchart LR
    MQIN[RabbitMQ command] --> LR[Worker runtime/handler<br/>Lâm]
    LR --> HS[S3 source loader<br/>Huy]
    HS --> HP[PDF/DOCX preview<br/>Huy]
    HP --> KE[Azure + OOXML extraction<br/>Kiệt]
    KE --> KF[OMML + Pix2Tex candidates<br/>Kiệt]
    KF --> KN[Document normalizer<br/>Kiệt]
    KN --> LRE[Rule risk evaluator<br/>Lâm]
    LRE --> LSR[GPT structure resolver<br/>Lâm]
    LSR --> LPV[Post-validator<br/>Lâm]
    LPV --> HA[S3 artifact store<br/>Huy]
    HA --> MQOUT[Progress/completed/failed events<br/>Lâm]
```

Ranh giới bàn giao giữa các thành viên:

| Điểm bàn giao | Người tạo | Người sử dụng | Contract |
|---|---|---|---|
| File đã tải | Huy | Huy/Kiệt | `SourceDocument` |
| Preview PDF và page images | Huy | Kiệt | `PreviewDocument` |
| Provider-neutral extraction | Kiệt | Kiệt | `RawExtraction` |
| Candidate công thức | Kiệt | Kiệt | `FormulaCandidateAssignment[]` |
| Block chuẩn hóa | Kiệt | Lâm | `DocumentBlock[]` |
| Risk và câu hỏi | Lâm | Pipeline | `ReviewIssue[]`, `StructuredQuestion[]` |
| Kết quả pipeline | Lâm/Pipeline | Huy | `ExamImportResult` |
| S3 references | Huy | Lâm/Handler | `StoredExamImportArtifacts` |

Các contract trên đã nằm trong:

- `app/schemas/exam_imports.py`
- `app/services/exam_import_stages.py`
- `app/pipelines/exam_import_pipeline.py`

Ba file này được **freeze sau 10:00 ngày 1**. Nếu cần thay đổi, Lâm là người tổng
hợp một PR contract nhỏ sau khi cả ba đồng ý; không tự sửa đồng thời trên ba
branch.

## 3. Phân công Huy — Source, preview và artifact

### Kết quả Huy phải bàn giao

1. Tải file nguồn từ S3 và kiểm tra metadata/checksum cơ bản.
2. Với PDF: giữ PDF làm canonical preview và render page images.
3. Với DOCX: convert sang PDF bằng LibreOffice headless rồi render page images.
4. Timeout, temporary directory và cleanup an toàn cho conversion.
5. Lưu `preview.pdf`, page images và `result.json` theo key idempotent từ `jobId`.
6. Trả đúng `SourceDocument`, `PreviewDocument` và
   `StoredExamImportArtifacts`.

### File Huy sở hữu

Tạo mới:

```text
app/services/exam_import/s3_source_loader.py
app/services/exam_import/preview_generator.py
app/services/exam_import/s3_artifact_store.py
tests/unit/services/exam_import/test_s3_source_loader.py
tests/unit/services/exam_import/test_preview_generator.py
tests/unit/services/exam_import/test_s3_artifact_store.py
```

Được sửa:

```text
app/clients/s3_client.py
app/services/storage_service.py
Dockerfile.worker
docker-compose.yml
```

Huy là owner của `Dockerfile.worker`. Dependency hệ thống như LibreOffice,
Poppler/PyMuPDF phải được Huy cập nhật một lần để tránh conflict Dockerfile.

### Acceptance criteria của Huy

- Cùng một `jobId` luôn ghi vào cùng artifact key.
- Không ghi đè file original.
- DOCX conversion có timeout và trả `PermanentJobError` cho file hỏng/password.
- `page_count` khớp số trang preview; page images giữ đúng thứ tự.
- Không dùng đường dẫn/temp filename lấy trực tiếp từ input để chạy shell.
- Unit test không gọi AWS thật hoặc LibreOffice thật; integration test riêng có
  thể dùng container/fixture.
- Không log file content, AWS credential hoặc presigned URL.

## 4. Phân công Kiệt — Extraction, formula và normalization

### Kết quả Kiệt phải bàn giao

1. Azure Layout extractor cho canonical PDF: text, table, figure/formula region,
   page number, confidence và polygon/BBox.
2. DOCX extractor đọc OOXML: paragraph, table, image và OMML.
3. OMML -> LaTeX candidate; không OCR lại công thức đã có OMML hợp lệ.
4. Crop image-formula/PDF formula region và gọi Pix2Tex với timeout.
5. Giữ đồng thời candidate Azure/OMML/Pix2Tex để Lâm phát hiện conflict.
6. Normalize mọi nguồn thành `DocumentBlock[]`, BBox `0..1`, ID ổn định.

### File Kiệt sở hữu

Tạo mới:

```text
app/services/exam_import/azure_layout_extractor.py
app/services/exam_import/docx_extractor.py
app/services/exam_import/omml_converter.py
app/services/exam_import/formula_extractor.py
app/services/exam_import/document_normalizer.py
tests/unit/services/exam_import/test_azure_layout_extractor.py
tests/unit/services/exam_import/test_docx_extractor.py
tests/unit/services/exam_import/test_formula_extractor.py
tests/unit/services/exam_import/test_document_normalizer.py
```

Được sửa:

```text
app/clients/azure_document_client.py
app/services/document_service.py
```

### Acceptance criteria của Kiệt

- Azure SDK response không lọt ra ngoài extractor.
- BBox dùng canonical preview page, không dùng “page” logic của DOCX trực tiếp.
- Mọi BBox đều nằm trong `0..1`; test đủ cả portrait và landscape.
- Không làm mất candidate có confidence thấp hoặc candidate đang conflict.
- OMML hợp lệ tạo candidate `source=omml`.
- Công thức ảnh tạo candidate `source=pix2tex`; timeout được phân loại retryable.
- Table/image extraction đạt mức cơ bản và giữ quan hệ page/BBox.
- Golden fixture có ít nhất: PDF thường, PDF scan, DOCX có OMML, DOCX có công
  thức ảnh và một case Azure/Pix2Tex bất đồng.

## 5. Phân công Lâm — Risk, GPT structure, validation và integration

### Kết quả Lâm phải bàn giao

1. Rule-based risk evaluator tạo `ReviewIssue` từ confidence, source conflict,
   invalid LaTeX, identity conflict và structure anomaly.
2. GPT structure resolver trả structured Pydantic output cho question, choices,
   multi-part và câu bị ngắt trang.
3. Post-validator cho question sequence, missing choice/figure và invalid LaTeX.
4. Compose tất cả adapter vào `ExamImportPipeline`, `ExamImportHandler` và
   `WorkerRuntime`; bật worker consume thật khi adapter đã sẵn sàng.
5. Integration test RabbitMQ cho success, retry và DLQ.
6. Structured log có `jobId`, `messageId`, `correlationId`, stage và duration.

### File Lâm sở hữu

Tạo mới:

```text
app/services/exam_import/rule_based_risk_evaluator.py
app/services/exam_import/openai_structure_resolver.py
app/services/exam_import/post_validator.py
app/workers/composition.py
tests/unit/services/exam_import/test_risk_evaluator.py
tests/unit/services/exam_import/test_structure_resolver.py
tests/unit/services/exam_import/test_post_validator.py
tests/integration/test_exam_import_worker.py
```

Được sửa:

```text
app/clients/openai_client.py
app/services/llm_service.py
app/worker.py
app/workers/handlers/exam_import_handler.py
app/workers/runtime.py
app/messaging/*
app/core/config.py
.env.example
```

Lâm là integration owner cho các file dùng chung:

```text
app/schemas/exam_imports.py
app/services/exam_import_stages.py
app/pipelines/exam_import_pipeline.py
requirements.txt
pyproject.toml
```

Huy/Kiệt gửi dependency cần thêm cho Lâm trước 15:00 mỗi ngày; Lâm cập nhật một
lần cuối ngày để tránh cả ba cùng conflict dependency files.

### Acceptance criteria của Lâm

- Risk engine có rule code/type/severity rõ ràng, không chỉ dựa confidence.
- Cùng một input phải cho cùng deterministic rule issues.
- GPT dùng structured output validate qua Pydantic; raw/invalid output không được
  đưa thẳng vào result.
- Prompt không gửi toàn bộ binary/base64 document.
- Post-validator chạy sau GPT và có unit test cho từng rule MVP.
- Consumer ACK chỉ sau khi artifact và completion event thành công.
- Transient exception vào retry queue; hết retry có failed event và DLQ.
- `app/worker.py` shutdown sạch và đóng consumer/connection trong `finally`.

## 6. Kế hoạch theo từng ngày

### Ngày 1 — Freeze contract và tạo adapter skeleton

Mục tiêu chung trước 10:00:

- Cả ba đọc `docs/EXAM_IMPORT_PIPELINE.md` và tài liệu này.
- Chạy baseline `python -m pytest -q`.
- Chốt 5 fixture synthetic, không dùng đề thật chứa dữ liệu nhạy cảm.
- Freeze `ExamImportRequested`, `DocumentBlock`, `ReviewIssue` và stage Protocol.

Song song:

| Thành viên | Công việc ngày 1 | Output cuối ngày |
|---|---|---|
| Huy | S3 source loader + artifact key convention | Load bytes bằng mock S3; test deterministic keys |
| Kiệt | Azure client/extractor mapping | Azure fixture -> `RawExtraction` |
| Lâm | Risk rules MVP + shared fixture `DocumentBlock[]` | Rule issues và unit tests |

Không ai chờ output thật của người khác: Kiệt dùng fake `PreviewDocument`, Lâm
dùng JSON fixture `DocumentBlock[]`.

### Ngày 2 — Preview, DOCX/formula và GPT structure

| Thành viên | Công việc ngày 2 | Output cuối ngày |
|---|---|---|
| Huy | PDF render; DOCX -> PDF; page images | `PreviewGenerator` qua unit test |
| Kiệt | OOXML paragraph/table/image; OMML -> LaTeX | DOCX fixture -> extraction + OMML candidate |
| Lâm | OpenAI structured resolver, prompt và invalid-output handling | Blocks fixture -> `StructuredQuestion[]` |

Đầu ra Huy chưa bắt buộc phải tích hợp với Kiệt trong ngày 2. Kiệt tiếp tục dùng
preview fixture để giữ tiến độ độc lập.

### Ngày 3 — Hoàn thiện từng nhánh

| Thành viên | Công việc ngày 3 | Output cuối ngày |
|---|---|---|
| Huy | S3 artifact store, cleanup/error handling, Docker dependencies | Preview/result được lưu bằng deterministic key |
| Kiệt | Pix2Tex adapter, crop formula, candidate merge, normalizer | `RawExtraction` -> `DocumentBlock[]` |
| Lâm | Post-validator, progress/failure event, worker composition skeleton | Pipeline chạy end-to-end bằng toàn bộ fake adapters |

Cuối ngày 3, mỗi người phải có PR riêng, test xanh và không sửa file ownership của
người khác.

### Ngày 4 — Integration có kiểm soát

Thứ tự merge/integration:

```text
1. Huy: source + preview + artifact
2. Kiệt: extraction + formula + normalize
3. Lâm: risk + GPT + validation + worker composition
4. Lâm: chạy integration pipeline và RabbitMQ
```

Phân công trong ngày:

- Huy sửa lỗi S3/LibreOffice/render phát hiện khi chạy file thật.
- Kiệt sửa BBox/candidate/source mapping trên preview thật của Huy.
- Lâm compose adapter thật, chạy PDF và DOCX qua worker, kiểm tra event/result.
- Mỗi lỗi được giao về đúng owner; integration branch không chứa fix tạm làm
  xuyên qua ownership nếu chưa thống nhất.

Gate cuối ngày 4:

- Một PDF và một DOCX chạy được từ command đến completed event.
- `result.json` parse được bằng `ExamImportResult`.
- Preview key tồn tại và mọi highlighted BBox nằm trong trang.
- Có ít nhất một `ReviewIssue` được tạo từ conflict fixture.

### Ngày 5 — Hardening, retry/DLQ và demo

Buổi sáng:

- Chạy toàn bộ golden fixtures.
- Test timeout Azure/OpenAI/Pix2Tex/S3.
- Test malformed command, permanent error, exhausted retry và DLQ.
- Kiểm tra duplicate `jobId` không tạo artifact trùng.

Buổi chiều:

- Fix blocker theo owner.
- Chạy `python -m pytest -q`, compile và Docker Compose smoke test.
- Review log không chứa secret/content.
- Cập nhật tài liệu configuration và known limitations.
- Freeze demo build; không thêm feature mới sau 15:00.

## 7. Cách làm để tránh block và conflict

### Branch/PR

```text
feature/exam-import-storage-preview-huy
feature/exam-import-extraction-kiet
feature/exam-import-intelligence-lam
integration/exam-import-mvp
```

Quy tắc:

1. Mỗi người chỉ sửa file mình sở hữu.
2. Dùng fake/fixture đúng Protocol thay vì chờ implementation của người trước.
3. Không import trực tiếp class của người khác; import qua Protocol/schema chung.
4. Không truyền Azure/OpenAI/Pix2Tex response thô sang stage khác.
5. Mỗi PR nhỏ hơn một ngày công và phải có test.
6. Rebase/merge integration branch vào 09:00 và 16:30; tránh merge ngẫu nhiên
   liên tục trong ngày.
7. Nếu contract thay đổi, dừng merge contract tối đa 30 phút, Lâm cập nhật code
   và cả ba cập nhật fixture; không để mỗi branch tự định nghĩa model riêng.

### Fixture chung

Tạo:

```text
tests/fixtures/exam_import/
├── sample_text.pdf
├── sample_scan.pdf
├── sample_omml.docx
├── sample_formula_image.docx
├── expected/
│   ├── raw_extraction.json
│   ├── document_blocks.json
│   ├── structured_questions.json
│   └── review_issues.json
└── README.md
```

Fixture phải synthetic hoặc đã được cho phép đưa vào repo.

## 8. Priority khi thiếu thời gian

P0 — bắt buộc hoàn thành:

- PDF/DOCX source + canonical preview.
- Azure text/layout/BBox.
- OOXML/OMML và Pix2Tex candidate cơ bản.
- `DocumentBlock`, rule conflict, GPT structure, post-validation.
- S3 result/preview artifact.
- RabbitMQ progress/completed/failed, retry và DLQ.
- Unit tests và một PDF + một DOCX end-to-end.

P1 — chỉ làm sau khi P0 xanh:

- Batch/GPU optimization cho Pix2Tex.
- Table reconstruction phức tạp.
- Nhiều chiến lược crop/deskew nâng cao.
- Prompt optimization theo từng môn học.
- Performance benchmark quy mô lớn.

Không cắt validation, idempotency hoặc retry/DLQ để đổi lấy thêm accuracy feature.

## 9. Definition of Done chung

Tính năng AI hoàn thành khi:

- `app/worker.py` consume được `exam.import.requested.v1` bằng adapter thật.
- PDF và DOCX fixture đều sinh canonical preview và `ExamImportResult` hợp lệ.
- Text/formula/image/table cơ bản có page/BBox đúng contract.
- OMML/Pix2Tex/Azure candidate được giữ lại và conflict tạo `ReviewIssue`.
- GPT output được Pydantic validate và post-validator chạy sau GPT.
- Artifact key idempotent; message không chứa binary hoặc result lớn.
- Success được ACK sau completion publish; transient error retry; terminal error
  phát failed event và vào DLQ.
- Toàn bộ test xanh trong `.venv` và Docker worker khởi động/shutdown sạch.
- Không còn `NotImplementedError` trên execution path của exam import.
- Known limitations được ghi vào `docs/EXAM_IMPORT_PIPELINE.md`.
