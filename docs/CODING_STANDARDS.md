# Quy chuẩn code — TuteClass AI Services

Tài liệu bắt buộc khi viết Python trong `AI_Services`: type hint, docstring, exception, logging, async, schema, timeout, và test trước khi push.

Contract exam import: [EXAM_IMPORT_PIPELINE.md](EXAM_IMPORT_PIPELINE.md).  
Contract content processing (bài làm / lời giải mẫu): [CONTENT_PROCESSING.md](CONTENT_PROCESSING.md).  
Phân công triển khai: [EXAM_IMPORT_5_DAY_TEAM_PLAN.md](EXAM_IMPORT_5_DAY_TEAM_PLAN.md).

**PR thiếu type hint/docstring ở public API, nuốt exception, `print()`, gọi provider thật trong unit test, hoặc chưa chạy test → chưa đạt review.**

---

## 1. Phân tầng

```text
api/          FastAPI: route, validate, map response — không chứa business logic
agents/       LangGraph cho workflow có nhánh/trạng thái
chains/       LangChain prompt → LLM, không cần graph
pipelines/    Workflow xác định (exam import, summarization…)
services/     Use case; stage implement Protocol, không import SDK provider
clients/      OpenAI, Azure, Voyage, S3, Backend HTTP
messaging/    RabbitMQ serialize / publish / consume / retry / DLQ
workers/      Handler theo job type; compose pipeline ở worker root
schemas/      Pydantic contract (API, queue, model trung gian)
core/         Settings, logging, exceptions
retrieval/    Load, chunk, embed, RAG
```

| Được | Không được |
|---|---|
| Pipeline phụ thuộc Protocol trong `exam_import_stages.py` | Pipeline import Azure / OpenAI / Pix2Tex SDK |
| Client trả kiểu trung gian (`RawExtraction`, DTO) | Truyền raw SDK response sang stage khác |
| RabbitMQ chỉ mang metadata + object key | Đưa PDF, ảnh, `DocumentBlock[]` đầy đủ vào message |
| Exception typed, log có `job_id` | `except Exception: pass` / `print()` |

Python **>= 3.11**. Field Pydantic và JSON queue dùng camelCase qua `APIModel`.

### Route / handler mỏng

`api/` chỉ validate và map response. Không viết hàng trăm dòng OCR/LLM trong FastAPI route.

Exam import **không** đi `POST /import` trong AI Services. Giáo viên upload ở Backend; AI nhận job RabbitMQ. Handler chỉ publish progress/completed/failed và gọi pipeline:

```python
outcome = await self._pipeline.run(job, publish_progress)
await self._event_publisher.publish(EXAM_IMPORT_COMPLETED_ROUTING_KEY, ...)
```

### Tách trách nhiệm theo stage có sẵn

Không gom OCR → LLM → normalize → validate → persistence vào một file. Bám Protocol và file đã phân công (`azure_layout_extractor.py`, `document_normalizer.py`, …). Không tạo cây folder `services/extraction|normalization|validation|import/` mới.

AI Services **không** có database nghiệp vụ. Persistence exam import là artifact S3 (`result.json`, `preview.pdf`) + event, không ghi Postgres Backend.

Ngoại lệ tích hợp RAG tự luận: AI được đọc/ghi index `knowledge_chunks` và
`knowledge_chunk_embeddings` qua `POSTGRES_DSN` trên pgvector hiện tại.
Backend sở hữu migration; AI không thực hiện DDL hoặc ghi bảng nghiệp vụ.
Migration phải tạo unique constraint `uq_knowledge_chunks_content_hash` trước
khi ingest. Provider embedding cũng phải được inject từ composition root.

### Dependency injection

Azure, OpenAI, Voyage, S3, RabbitMQ được tạo ở composition root (`app/worker.py` / `WorkerRuntime`) rồi **inject** vào pipeline và handler. Cấm `AzureDocumentClient()` / `OpenAI()` bên trong stage. HTTP dùng FastAPI `Depends` khi có route; worker dùng constructor injection.

---

## 2. Type hint

Mọi hàm, method, thuộc tính public **phải** có type hint đầy đủ, gồm kiểu trả về.

```python
async def extract(
    self,
    source: SourceDocument,
    preview: PreviewDocument,
) -> RawExtraction:
    ...
```

Quy tắc:

- Dùng built-in generics: `list[str]`, `dict[str, Any]`, `tuple[bytes, ...]`.
- Optional: `PreviewDocument | None`, không dùng `Optional[T]` trừ file cũ chưa đổi.
- Callback / protocol: `collections.abc` (`Callable`, `Awaitable`, `Mapping`, `Protocol`).
- Không dùng `Any` nếu đã có schema/dataclass; `Any` chỉ cho metadata phụ, phải ghi rõ trong docstring.
- Public function không được thiếu return type. `-> None` bắt buộc nếu không trả giá trị.
- Prefer `dataclass(frozen=True, slots=True)` cho object nội bộ không serialize; Pydantic (`APIModel`) cho contract ra ngoài process.

Kiểm tra mental trước khi push: signature đọc được mà không cần mở body.

---

## 3. Docstring

Public module, class, function, exception phải có docstring **rõ nghĩa**: làm gì, input, output, lỗi nào được raise.

Dùng Google style:

```python
class AzureLayoutExtractor:
    """Map Azure Document Intelligence layout output to RawExtraction.

    Azure SDK types must not escape this class. Bounding boxes are normalized
    to the canonical preview page in the range 0..1.

    Args:
        client: Thin Azure client from ``app.clients.azure_document_client``.

    Raises:
        PermanentJobError: File is encrypted, corrupt, or unsupported.
        RetryableJobError: Provider timeout, rate limit, or transient outage.
    """

    async def extract(
        self,
        source: SourceDocument,
        preview: PreviewDocument,
    ) -> RawExtraction:
        """Extract text, tables, figures, and formula regions from a PDF preview.

        Args:
            source: Original uploaded bytes and declared source type.
            preview: Canonical preview the frontend will highlight against.

        Returns:
            Provider-neutral blocks. Does not drop low-confidence candidates.

        Raises:
            PermanentJobError: Preview or source cannot be processed.
            RetryableJobError: Azure is temporarily unavailable.
        """
```

Yêu cầu tối thiểu:

- Module: một câu mục đích ở dòng đầu file.
- Class/function: mục đích + side effect quan trọng (ghi S3, publish event).
- `Args` / `Returns` / `Raises` khi hàm không hiển nhiên từ type hint.
- Không copy lại tên biến; nói invariant (BBox `0..1`, không ghi đè original, idempotent theo `jobId`).

---

## 4. Exception handling

### Không làm

```python
try:
    ...
except Exception:
    pass

try:
    ...
except Exception:
    print("error")
```

Nuốt lỗi, `except Exception` rồi im lặng, hoặc in ra stdout đều **cấm** trên execution path.

`except Exception` chỉ chấp nhận ở **biên hệ thống** (consumer, worker `finally`) khi:

1. Đã log `logger.exception(...)` với `job_id` / `message_id`.
2. Phân loại retry vs terminal, hoặc re-raise typed error.
3. Không che giấu failure của job (ACK sai, mất event).

Ví dụ hợp lệ ở message layer (đã có trong `MessageConsumer`): bắt `PermanentJobError` → DLQ; exception khác → retry; log rồi reject/ack có chủ đích.

### Exception có nghĩa

Kế thừa `AIServiceError` trong `app/core/exceptions.py`. Thêm loại mới khi domain cần — không raise `Exception("fail")` trần.

Đã có:

| Class | Khi nào |
|---|---|
| `AIServiceError` | Base cho lỗi nghiệp vụ AI Services |
| `ExternalServiceError` | Provider/S3/Backend HTTP lỗi |
| `JobValidationError` | Payload job sai schema/invariant |
| `PermanentJobError` | Retry không bao giờ thành công |
| `RetryableJobError` | Timeout, rate limit, mạng tạm thời |

Thêm exception domain khi failure mode khác nhau:

```python
class ExamExtractionError(AIServiceError):
    """Raised when exam extraction cannot produce usable blocks."""


class InvalidFormulaFormatError(ExamExtractionError):
    """Raised when a LaTeX/OMML candidate is structurally invalid."""
```

Xử lý **đúng tầng**:

| Tầng | Việc |
|---|---|
| Client | Bọc SDK error → `RetryableJobError` / `PermanentJobError` / `ExternalServiceError` |
| Stage / service | Raise typed domain error; không retry vòng trong nếu message layer đã retry |
| Pipeline | Không nuốt lỗi stage; để handler/consumer quyết định ACK |
| Handler / consumer | Log, progress/failed event, retry, DLQ |
| API | Map typed error → HTTP; không trả stack hoặc secret |

`PermanentJobError` (xem pipeline doc): MIME/signature sai, PDF password, file hỏng, vượt hard limit, invariant không sửa được bằng retry.

`RetryableJobError` / exception transient: Azure/OpenAI/Pix2Tex timeout hoặc rate limit; S3/RabbitMQ/mạng tạm xuống.

Không tự viết vòng retry trong từng stage trừ retry ngắn của SDK có giới hạn rõ. **Không retry vô hạn.** Retry/DLQ do `MessageConsumer` (bounded `RABBITMQ_MAX_RETRIES`).

Mọi gọi Azure, OpenAI, Pix2Tex, S3, Backend HTTP phải có **timeout**. Thiếu timeout rồi `await client.analyze(...)` coi như chưa đạt. Timeout / rate limit → `RetryableJobError`; không bọc thêm vòng retry trong extractor.

---

## 5. Logging — không `print()`

```python
import logging

logger = logging.getLogger(__name__)
```

Không:

```python
print("Processing document...")
```

Nên:

```python
logger.info("Processing document document_id=%s job_id=%s", document_id, job_id)
```

Quy tắc:

- Dùng `%s` (lazy formatting), không `logger.info(f"...")` cho production log.
- Structured key: `job_id`, `message_id`, `correlation_id`, `document_id`, `stage`, `duration_ms`.
- `info`: tiến trình bình thường; `warning`: retry/degraded; `error` / `exception`: failure.
- `logger.exception` trong `except` khi cần stack trace.
- Cấu hình process-wide: `app.core.logging.configure_logging`.

### Cấm log

- API key, Azure key, AWS secret
- JWT, session token, password
- Presigned URL đầy đủ
- Nội dung đề, OCR raw, PII học sinh (tên, email, điểm) trừ id đã được phép
- File bytes / base64

Log id và metadata, không log payload nhạy cảm.

---

## 6. Test

### Chạy test trước khi push (bắt buộc)

Từ thư mục `AI_Services`, sau khi activate `.venv`:

```powershell
python -m pytest -q
```

Không activate:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Linux/macOS:

```bash
python -m pytest -q
```

Không push khi test đỏ, hoặc khi thêm stage/handler mà không có test cho happy path và ít nhất một failure path.

### Không gọi AI / cloud thật trong unit test

Unit test **cấm**:

- Gọi OpenAI, Azure Document Intelligence, Pix2Tex, S3, RabbitMQ, Backend HTTP thật
- Đọc credential từ `.env` để hit provider
- Sleep chờ network

Dùng `unittest.mock.AsyncMock` / fake implement Protocol / JSON fixture trong `tests/fixtures/`.

Integration test (thư mục `tests/integration/`) mới được dùng container/fixture hạ tầng; vẫn không bắt buộc gọi LLM/Azure có phí trừ khi team chốt smoke test riêng.

### Case bắt buộc (exam import và stage liên quan)

Mỗi extractor / normalizer / risk / structure / pipeline test suite phải cover:

| Case | Kỳ vọng |
|---|---|
| Input hợp lệ | Trả contract đúng (`RawExtraction`, `DocumentBlock[]`, `ExamImportResult`) |
| Input thiếu field | `ValidationError` hoặc `JobValidationError`; không xử lý im lặng |
| OCR sai | Giữ candidate thấp confidence; risk/issue, không drop |
| Formula sai format | Issue hoặc typed error; không nhét LaTeX hỏng vào result như đúng |
| Question không có answer | `ReviewIssue` (missing choice/answer), không coi là success ẩn |
| Duplicate question | Phát hiện / issue; không nhân đôi id block không ổn định |
| Empty document | `PermanentJobError` hoặc issue terminal rõ; không `result` giả rỗng thành công nếu invariant cấm |
| Exception từ AI provider | Map timeout/rate limit → retryable; auth/unsupported → permanent; unit test **mock** exception, không gọi API thật |

Thêm khi đụng S3/preview: file hỏng, password PDF, idempotent `jobId`, không ghi đè original.

Fixture synthetic only — không commit đề thật chứa dữ liệu nhạy cảm.

---

## 7. Ví dụ đơn vị test (mock provider)

```python
import pytest
from unittest.mock import AsyncMock

from app.core.exceptions import RetryableJobError
from app.services.exam_import.azure_layout_extractor import AzureLayoutExtractor


@pytest.mark.asyncio
async def test_valid_layout_maps_to_raw_extraction(fake_preview, azure_layout_fixture):
    client = AsyncMock()
    client.analyze.return_value = azure_layout_fixture
    extractor = AzureLayoutExtractor(client)

    result = await extractor.extract(source, fake_preview)

    assert result.blocks
    assert all(block.page_number >= 1 for block in result.blocks)


@pytest.mark.asyncio
async def test_provider_timeout_is_retryable(fake_preview, source):
    client = AsyncMock()
    client.analyze.side_effect = TimeoutError("azure timeout")
    extractor = AzureLayoutExtractor(client)

    with pytest.raises(RetryableJobError):
        await extractor.extract(source, fake_preview)
```

Không `pytest.mark.skip` chỉ vì chưa có key Azure.

---

## 8. Async và blocking I/O

`async def` không biến code blocking thành non-blocking. Tránh gọi I/O sync trên event loop (FastAPI hoặc worker `aio-pika`):

```python
async def handle(self, job: ExamImportRequested) -> None:
    response = requests.get(...)  # cấm — nghẽn event loop
```

Dùng client async (`httpx`, SDK async) hoặc `asyncio.to_thread` / process pool cho LibreOffice, render PDF, Pix2Tex sync. Hàm thuần CPU nhỏ không bắt buộc `async`. Không phải mọi hàm trong project đều phải `async`.

---

## 9. Schema Pydantic — không dict lung tung

Input/output giữa stage, queue và API dùng model trong `app/schemas/`, không `data["question"]`.

Dùng `StructuredQuestion`, `DocumentBlock`, `Candidate`, `ReviewIssue`, `ExamImportResult` đã freeze. **Không** tạo `ExtractedQuestion` / schema song song trùng nghĩa.

```python
# không
payload["questions"][0]["answer"]

# nên
question.stem
question.choices
question.answer
```

### Structured output từ LLM

Không parse text tự do (`Question 1:\nA...\nAnswer: B`). Structure resolver phải dùng structured output, validate bằng Pydantic. JSON không hợp schema không đưa thẳng vào `ExamImportResult`. Prompt không gửi binary/base64 toàn bộ đề.

---

## 10. Đồng bộ tài liệu

| Thay đổi | Cập nhật |
|---|---|
| Stage, RabbitMQ contract, artifact key | [EXAM_IMPORT_PIPELINE.md](EXAM_IMPORT_PIPELINE.md) |
| Phân công, fixture, DoD | [EXAM_IMPORT_5_DAY_TEAM_PLAN.md](EXAM_IMPORT_5_DAY_TEAM_PLAN.md) |
| Module, runtime, local setup | [README.md](../README.md) |
| Quy tắc code (file này) | `docs/CODING_STANDARDS.md` |


### Automated review checks

Run `python -m ruff check app tests` and `python -m mypy app` together with
pytest before review. Ruff checks public module/class/function docstrings in
`app/`; test functions are exempt from docstring rules. Mypy targets Python 3.11.
NumPy, Torch, and Pix2Tex third-party imports are not traversed by mypy because
installed stubs may require a newer Python syntax; application annotations still
remain checked.

Official rubric index replacement must match camelCase metadata and historical
snake_case aliases. Generate embeddings before mutating storage, then delete old
chunks and upsert the new chunks/vectors on one connection in one transaction.
Serialize concurrent replacement of the same document with a transaction-scoped
lock. Failure rolls back the replacement and preserves the previous index.
