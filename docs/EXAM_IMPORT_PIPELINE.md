# Hướng dẫn phát triển Exam Import Pipeline

Tài liệu này là context kỹ thuật chung cho luồng giáo viên upload đề PDF/DOCX,
AI trích xuất câu hỏi và giáo viên review trước khi publish. Đây là tài liệu dành
cho cả Backend, AI và Frontend; contract trong source code là nguồn sự thật cuối
cùng khi tài liệu và code khác nhau.

## 1. Trạng thái hiện tại

Repo đã có:

- Contract version 1 cho command và event RabbitMQ.
- Ba model trung gian chính: `DocumentBlock`, `Candidate`, `ReviewIssue`.
- `ExamImportPipeline` điều phối các stage theo thứ tự cố định.
- Protocol cho từng stage để có thể triển khai và test độc lập.
- RabbitMQ durable topology, publisher confirm, manual ACK, bounded retry và DLQ.
- Handler phát progress, completion và terminal failure event.
- Adapter thật đã được compose vào `WorkerRuntime`: S3 source/artifact, preview (PDF passthrough; DOCX qua LibreOffice), Mathpix `/v3/pdf` (mặc định), parser deterministic + GPT chỉ ambiguity, post-validator. Azure Layout + OMML + Pix2Tex vẫn có sau `EXAM_IMPORT_OCR_PROVIDER=azure`.
- Worker mặc định `EXAM_IMPORT_PIPELINE_MODE=real` và `EXAM_IMPORT_OCR_PROVIDER=mathpix`. Mode `fake` chỉ dùng cho test messaging skeleton.
- GPT không được giải đề: `EXAM_IMPORT_LLM_ALLOW_ANSWER_EXTRACTION=false` (mặc định) strip `answer`.
- Unit test không gọi provider trả phí. Live RabbitMQ: `pytest -m requires_broker`. Smoke Mathpix/GPT/S3: `python scripts/smoke_exam_import.py`.

`AzureDocumentClient.analyze` vẫn raise `NotImplementedError`; exam import dùng `analyze_layout`.

Azure layout (Math parity): gọi `prebuilt-layout` **từng trang** (`pages="N"`),
`AnalyzeDocumentRequest(bytes_source=...)`, `output_content_format=MARKDOWN`,
`features=[FORMULAS]`, rồi merge + remap `page_number` về chỉ số trang preview thật.

## 2. Mục tiêu và nguyên tắc

Luồng MVP:

```text
Teacher -> BE upload -> S3 original -> RabbitMQ command
                                      -> AI worker
                                      -> canonical preview
                                      -> extraction/formula/normalize
                                      -> risk/GPT/post-validation
                                      -> S3 result + preview
                                      -> RabbitMQ events -> BE
                                      -> Teacher review -> Verified -> Publish
```

Các nguyên tắc bắt buộc:

1. File gốc không bị AI thay thế hoặc ghi đè.
2. BBox luôn tham chiếu canonical preview mà FE đang hiển thị.
3. BBox trong model trung gian được normalize về `0..1`.
4. RabbitMQ chỉ mang metadata và object reference, không mang PDF, ảnh hoặc toàn
   bộ `DocumentBlock[]`.
5. Azure, Pix2Tex, Mathpix và OpenAI chỉ xuất dữ liệu qua stage interface; pipeline không
   import SDK của provider.
6. Job có thể được giao nhiều lần. Mọi side effect phải idempotent theo `jobId`.
7. Chỉ BE được chuyển workflow từ `reviewRequired` sang `verified/published`.

## 3. Ranh giới trách nhiệm

### Backend

- Validate extension, MIME, kích thước và quyền truy cập.
- Tạo `ImportJob`, lưu file gốc lên S3 và publish command bằng outbox.
- Consume event AI theo `eventId` một cách idempotent.
- Lưu workflow state, teacher correction và lịch sử verify.
- Chặn publish nếu document chưa verified.

### AI Service

- Consume command, tải file nguồn và tạo canonical preview.
- Extract text, formula, image, table và BBox.
- Normalize, đánh giá risk, resolve structure và post-validate.
- Lưu artifact theo key xác định từ `jobId`.
- Publish progress/completed/failed event.

### Frontend

- Hiển thị canonical preview do AI trả về.
- Highlight bằng `pageNumber + bbox`.
- Chỉ phụ thuộc vào `ReviewIssue`, không phụ thuộc schema Azure/Pix2Tex.

## 4. RabbitMQ contract

Topology mặc định:

| Thành phần | Tên |
|---|---|
| Command exchange | `tuteclass.ai.commands` |
| Event exchange | `tuteclass.ai.events` |
| Retry exchange | `tuteclass.ai.retry` |
| Dead-letter exchange | `tuteclass.ai.dead-letter` |
| Main queue | `ai.exam-import.v1` |
| Retry queue | `ai.exam-import.retry.v1` |
| Dead-letter queue | `ai.dead-letter.v1` |

Routing keys:

| Hướng | Routing key | Pydantic model |
|---|---|---|
| BE -> AI | `exam.import.requested.v1` | `ExamImportRequested` |
| AI -> BE | `exam.import.progressed.v1` | `ExamImportProgressed` |
| AI -> BE | `exam.import.completed.v1` | `ExamImportCompleted` |
| AI -> BE | `exam.import.failed.v1` | `ExamImportFailed` |

Contract được serialize camelCase để tương thích .NET. Ví dụ command:

```json
{
  "schemaVersion": 1,
  "messageId": "50e73853-d1c7-4970-b6a3-83fdd8f725e5",
  "jobId": "8a91f905-483f-4245-89a8-571304ff8b44",
  "jobType": "ai.exam.import",
  "correlationId": "trace-or-request-id",
  "requestedAt": "2026-08-18T08:00:00Z",
  "documentId": "cb55a68b-7784-49e9-8bbc-c54170f71cc0",
  "tenantId": "6166ff76-9b5f-4222-a250-6c0de5f39e89",
  "source": {
    "key": "imports/8a91f905/original.docx",
    "bucket": "tuteclass",
    "etag": "source-etag",
    "contentType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
  },
  "sourceType": "docx",
  "originalFileName": "de-thi.docx"
}
```

Quy tắc xử lý message:

- ACK chỉ sau khi pipeline hoàn thành, artifact đã lưu và completion event đã
  được broker confirm.
- Payload sai schema hoặc `PermanentJobError` đi thẳng DLQ.
- Exception khác được coi là transient và retry tối đa
  `RABBITMQ_MAX_RETRIES` lần.
- Retry được publish sang retry exchange; chỉ khi broker confirm thì original
  message mới được ACK.
- Khi hết retry, handler phát failed event rồi message được dead-letter.
- BE phải deduplicate command theo `messageId/jobId`; AI và BE đều phải
  deduplicate event theo `eventId`.

## 5. Pipeline stage contract

Thứ tự **thực thi Math-like** (DOCX → PDF rồi xử lý thuần PDF):

```text
download → preview (DOCX→PDF) → Azure extract
  → normalize (Azure blocks)
  → crop fig/table/formula
  → Pix2Tex trên formula crops
  → normalize + formula_decision rules
  → risk → GPT (tách câu / gắn image / sửa + đáp án) → validate
  → S3: preview + pages + fig/table crops (+ formula nếu KEEP) + result.json
```

`DocxExtractor`/OMML merge **tạm không wire** (backlog). Progress enum vẫn dùng tên stage cũ; normalize có thể báo trước `processingFormulas` vì crop/Pix nằm trong nhóm formulas.

Thứ tự nằm trong `app/pipelines/exam_import_pipeline.py`:

```text
ExamSourceLoader
  -> PreviewGenerator
  -> DocumentExtractor
  -> FormulaExtractor
  -> DocumentNormalizer
  -> RiskEvaluator
  -> StructureResolver
  -> PostValidator
  -> ExamImportArtifactStore
```

Interface của các stage nằm trong `app/services/exam_import_stages.py`.
Implementation provider phải tạo ở file riêng, ví dụ:

```text
app/services/exam_import/
├── s3_source_loader.py
├── mathpix_layout_extractor.py
├── mathpix_preview_generator.py
├── noop_formula_extractor.py
├── question_parser.py
├── hybrid_structure_resolver.py
├── azure_layout_extractor.py          # fallback EXAM_IMPORT_OCR_PROVIDER=azure
├── libreoffice_preview_generator.py  # Azure path
├── omml_formula_extractor.py         # Azure path
├── pix2tex_formula_extractor.py      # Azure path
├── default_document_normalizer.py
├── rule_based_risk_evaluator.py
├── openai_structure_resolver.py
├── default_post_validator.py
└── s3_artifact_store.py
```

Không sửa signature của Protocol khi chỉ triển khai một provider. Nếu contract
thật sự thiếu dữ liệu, thảo luận và sửa contract trước, sau đó cập nhật test.

### Chia việc gợi ý

1. Source + artifact storage: S3 download/upload, deterministic keys, checksum.
2. Preview: PDF passthrough/render; DOCX -> PDF bằng LibreOffice headless; render
   page images khi cần crop.
3. Azure extraction: text/table/figure/formula region và normalized BBox.
4. DOCX extraction: OOXML paragraph/table/image và OMML -> LaTeX.
5. Formula OCR: crop formula region, Pix2Tex, timeout/batch handling.
6. Normalizer: merge OOXML/Azure/Pix2Tex thành `DocumentBlock[]`.
7. Rule engine: confidence, source disagreement, LaTeX và structure risk.
8. Structure resolver: strict structured output cho question/choice/multi-part.
9. Post-validator: question sequence, missing choice/figure, invalid LaTeX.
10. Worker composition + integration test với RabbitMQ/S3 thật hoặc container.

Mỗi pull request nên giới hạn trong một hoặc hai stage và dùng fake cho các
stage còn lại.

## 6. Model trung gian

### `DocumentBlock`

- `blockId`: định danh ổn định trong một processing version.
- `pageNumber`: bắt đầu từ 1.
- `blockType`: `text`, `formula`, `image`, `table`.
- `bbox`: tọa độ normalized so với canonical preview.
- `candidates`: các dự đoán từ Azure/OMML/Pix2Tex/teacher.
- `metadata`: chỉ dùng cho dữ liệu phụ, không thay thế field có contract rõ.
  Ví dụ: `formula_decision`, `chosen_latex`, `crop_filename` (`fig_1.png` / …).

### `StructuredQuestion`

- `image` (optional): basename crop Math-style (`fig_N.png` / `table_N.png`) khi câu gắn hình/bảng.
- Formula vẫn ưu tiên LaTeX trong `stem`; `formula_*.png` chủ yếu cho review/debug metadata.

### `Candidate`

- `source`: nguồn dự đoán.
- `value`: text hoặc LaTeX.
- `confidence`: nullable; OMML không bắt buộc có confidence.
- Không xóa candidate thua cuộc vì cần hiển thị conflict và đánh giá accuracy.

### `ReviewIssue`

- FE chỉ cần hiểu model này để scroll/highlight/review.
- Issue phải có `pageNumber`; nên có `blockId` và `bbox` nếu xác định được vùng.
- `severity` dùng để sắp xếp, `status` do workflow review quản lý.

## 7. Artifact layout và idempotency

Key đề xuất:

```text
imports/{jobId}/original-reference.json
imports/{jobId}/preview.pdf
imports/{jobId}/pages/0001.png
imports/{jobId}/mathpix/result.mmd
imports/{jobId}/mathpix/lines.json
imports/{jobId}/mathpix/result.mmd.zip
imports/{jobId}/figures/fig_001.png
imports/{jobId}/crops/fig_1.png
imports/{jobId}/crops/table_1.png
imports/{jobId}/crops/formula_1.png
imports/{jobId}/result.json
imports/{jobId}/provider/azure.json
```

Media crops are Math-style PNGs (`fig_N` / `table_N` / `formula_N`) produced from
IMAGE/TABLE/FORMULA bboxes on `preview.pdf`. `StructuredQuestion.image` stores the
basename (e.g. `table_1.png`); full object key is
`imports/{jobId}/crops/{filename}`. **By default** (`EXAM_IMPORT_KEEP_FORMULA_CROPS=false`)
only `fig_*` / `table_*` are uploaded; `formula_*` stay in-memory for Pix2Tex/GPT.
Completion events still only require `preview.pdf` + `result.json` refs.

`result.json` chứa `ExamImportResult`. Completion event chỉ chứa key tới result,
preview và issue summary. Ghi lại cùng một key phải an toàn; nếu muốn giữ lịch sử
model thì thêm `processingVersion` vào key.

Không ACK original command trước khi:

1. `result.json` và `preview.pdf` đã được lưu thành công.
2. Completion event đã được RabbitMQ publisher-confirm.

## 8. Phân loại lỗi

Dùng `PermanentJobError` cho:

- MIME/extension hoặc file signature không hợp lệ.
- PDF có password mà hệ thống không hỗ trợ.
- File hỏng, document vượt hard limit.
- Contract hoặc invariant không thể khôi phục bằng retry.

Dùng exception thông thường hoặc `RetryableJobError` cho:

- Azure/OpenAI/Pix2Tex timeout hoặc rate limit.
- S3/RabbitMQ/network tạm thời không sẵn sàng.

Không tự viết vòng retry trong từng stage nếu lỗi đã được retry ở message layer,
trừ retry ngắn do SDK thực hiện và có giới hạn rõ ràng.

## 9. Compose worker sau khi có adapter

`WorkerRuntime` đã đóng gói connection, topology, publisher và consumer. Khi các
adapter sẵn sàng, composition root trong `app/worker.py` cần làm đúng thứ tự:

```python
runtime = WorkerRuntime(settings)
pipeline = ExamImportPipeline(
    source_loader=...,
    preview_generator=...,
    document_extractor=...,
    formula_extractor=...,
    normalizer=...,
    risk_evaluator=...,
    structure_resolver=...,
    post_validator=...,
    artifact_store=...,
)
handler = ExamImportHandler(pipeline, runtime.event_publisher)
runtime.register_exam_import_handler(handler)
await runtime.start()
```

Sau đó giữ process sống cho tới signal và luôn gọi `await runtime.close()` trong
`finally`. Không đặt provider construction bên trong handler hoặc pipeline.

## 10. Local setup và test

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest -q
```

Nếu không activate environment:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Linux/macOS:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
```

Khởi động hạ tầng local:

```powershell
Copy-Item .env.example .env
docker compose up --build   # RabbitMQ + Postgres chạy từ compose của BackEnd
```

`docker-compose.yml` đọc `.env.example` làm mặc định và `.env` làm override nếu
tồn tại. Không commit `.env`.

### Test bắt buộc cho mỗi stage

- Happy path với fixture nhỏ.
- Invalid input/permanent error.
- Timeout/transient error.
- Contract camelCase nếu thay đổi schema RabbitMQ.
- Golden test cho BBox/OMML/formula normalization nếu output có tính xác định.

Integration test RabbitMQ phải xác minh ít nhất:

- Success -> ACK và completion event.
- Transient failure -> retry queue -> main queue.
- Exhausted retry -> failed event + DLQ.
- Duplicate `jobId` không tạo artifact hoặc business record trùng.

## 11. Definition of Done cho MVP

- PDF và DOCX fixture đều tạo được canonical preview.
- BBox highlight khớp preview trên ít nhất bộ golden documents đã thống nhất.
- Có text/formula/image/table extraction cơ bản.
- OMML được ưu tiên, image formula có candidate Pix2Tex.
- Conflict tạo đúng `ReviewIssue` và severity.
- GPT structured output được validate bằng Pydantic, không dùng raw JSON tự do.
- Post-validator bắt được missing choice/figure, sequence và invalid LaTeX.
- Result/artifact idempotent theo `jobId`.
- Retry/DLQ và failure event đã có integration test.
- BE bắt buộc teacher verify trước publish.
- Log có `jobId`, `messageId`, `correlationId`, stage và duration; không log file
  content, credentials hoặc presigned URL.

## 12. Những điều chưa làm trong MVP

- Handwriting, PPTX, auto-publish.
- Fine-tune model hoặc risk ML model riêng.
- Vision model cho toàn bộ document.
- Multi-OCR voting phức tạp.
- Cho AI Service ghi trực tiếp vào database của Backend.

## 13. Known limitations (exam import)

- DOCX preview cần LibreOffice headless trong worker image (hoặc trên PATH nếu chạy host).
- Pix2Tex chạy CPU, load lazy; thiếu package hoặc lỗi load model thì formula OCR `PermanentJobError`.
- OMML không match Azure region thì `bbox=None` và `needs_review`.
- Nhiều đề Word cũ nhúng công thức dạng **OLE/WMF** (không phải OMML). `DocxExtractor` không chuyển OLE → LaTeX; sau LibreOffice convert, formula phụ thuộc Azure layout + Pix2Tex trên `preview.pdf`. Fixture `11_ktra-gt-chuong-i-ham-so-de-1_chinh sua.docx` thuộc nhóm này.
- GPT structure: **theo trang** (port Math) — mỗi `page_number` một GPT call, mang `unfinished_from_previous_page` khi stem Đúng/Sai dở trang, rồi `merge_split_essay_questions` + renumber `sequence`. Trong trang quá dài mới window theo `max_blocks_per_batch`. Prompt cứng: một object / `Câu N`; PHẦN II giữ a–d cùng stem. Post-process: drop hallucinate / formula-only invented, dedupe sequence gần trùng, thay `:formula:`/`[formula]` **tuần tự** theo FORMULA `source_block_ids` (lock/`chosen_latex`); post-validate `FormulaPlaceholderRule` + `QuestionMarkerCountRule`.
- **Media crops** (port Math): Azure → crop → Pix2Tex trên `formula_*` → rules → GPT. Upload S3 `fig_`/`table_`; `formula_*` mặc định không lưu (`EXAM_IMPORT_KEEP_FORMULA_CROPS`). GPT 3 việc: tách câu; gắn `image` fig/table (multimodal khi có hình); sửa chỗ chưa chắc + `questionType` mcq/essay + `answers[]` (nhiều đáp án đúng được).
- **Formula decision**: geometry/vector + `math_structure_conflict` + **OCR garbage gate** (nested `\scriptstyle` / `\mathrm{semmmm}`) — không lock Pix junk.
- DOCX: chỉ LibreOffice→PDF + Azure; OMML/`DocxExtractor` tạm tắt.
- **Formula decision** (port Math): sau normalize gắn `metadata.formula_decision` = `lock` | `needs_llm` | `review` | `not_formula`; GPT nhận 3 bucket; thêm `has_invalid_latex` / `identity_conflict` / `prefer_azure_on_identity`. Risk bỏ `formulaConflict` khi đã `lock`/`not_formula`.
- Pix2Tex: crop ưu tiên **PDF Matrix(2,2)** từ `preview.pdf_content` (fallback PNG trang 96 DPI); recognizer trả `FormulaOcrResult` (LaTeX + mean token confidence khi decode path chạy được).
- Đo quality: `quality_exam_import_local.py` trên `detoan1trang.pdf` (kỳ vọng ~8 câu, giảm `:formula:` sót / conflict). Re-measure sau port này khi Docker Desktop bật + rebuild/cp worker.
- Scan/handwriting kém hơn PDF text; fixture `sample_scan.pdf` / `detoan1trang.pdf` là raster, không phải OCR golden wording.
- Default `pytest -q` bỏ qua `requires_broker` và `requires_providers`. Smoke thật tốn token và cần `.env`.
- Log không được chứa file content, credential, hoặc presigned URL.
- Schema `ExamImportResult` / message contracts: **Lâm** map theo `ai-services-integration-contract.md` (BE). Field optional mới: `questions[].image` (basename crop). Completed event **không** bắt buộc liệt kê crop keys.

### Blockers còn lại cho team

- **Lâm:** BE integration contract (RMQ topology, S3 keys `imports/{jobId}/...`, command/events, adapter `result.json` ↔ BE loader).
- **Kiệt (sau):** OLE/WMF native không nằm MVP; cải thiện tiếp qua path preview→Azure→Pix2Tex + đo quality lại 2 đề thật.
- **Huy/BE:** mapping `ExamImportResult` → Exam sau khi AI artifact + event xanh.
