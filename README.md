# TuteClass AI Services

Modular-monolith repository for TuteClass AI workflows. It exposes a synchronous
FastAPI runtime (`ai-api`) and an asynchronous RabbitMQ worker runtime
(`ai-worker`) while keeping feature modules in one deployable codebase.

```text
.NET 8 Backend
   │
   ├── HTTP ─────→ FastAPI (ai-api)
   │
   └── RabbitMQ ─→ Worker (ai-worker)
```

The .NET Backend owns users, classes, assignments, scores, authorization,
business logic, chat history, and AI job state. AI Services exchanges business data over internal HTTP and RabbitMQ. Essay RAG
is an explicit exception: it reads/writes the `knowledge_chunks` and
`knowledge_chunk_embeddings` index through `POSTGRES_DSN`, currently on the Backend
pgvector database. Backend owns schema migrations; AI Services must not alter
schema or write business tables. Deploy the `uq_knowledge_chunks_content_hash`
unique constraint migration before knowledge ingestion.

Teacher answer files can be extracted independently of student attempts through
the internal `POST /api/v1/essay-grading/extract-teacher-reference` endpoint.
It accepts durable image/PDF/DOCX object references and returns a versioned OCR
draft plus its stored artifact. Backend authorizes the sources, obtains teacher
approval, and sends the approved text as `rawSolution` for single or batch rubric
generation. See the [essay grading contract](docs/ESSAY_GRADING_RUBRIC_FRONTEND_BACKEND_CONTRACT.md#ai-teacher-reference-extraction-and-rubric-inputs-2026-10-04)
for request fields, partial failures, and stale-result handling.

## AI architecture

LangGraph is reserved for stateful, conditional agent orchestration such as the
Teaching Assistant. LangChain provides prompts, tools, structured-output
boundaries, and simple chains. Deterministic workflows remain pipelines, while
RAG-specific loading, chunking, and pgvector retrieval live in `retrieval/` (vectors are stored in the Backend Postgres, table `knowledge_chunk_embeddings`).

```text
FastAPI
   ↓
Teaching Assistant Agent
   ↓
LangGraph
   ↓
Nodes / LangChain Tools
   ↓
BackendClient / Retrieval / Services
```

```text
RabbitMQ
   ↓
Worker
   ↓
Handler
   ↓
Pipeline
   ↓
Chain / Retrieval / Service
   ↓
External Client
```

Graph state is ephemeral for one invocation. The .NET Backend owns persistent
chat history and sends only the recent conversation context required by the AI
API. No database or LangGraph checkpoint store exists in this service.

## Local setup

Create a local environment file and provide credentials only for the managed
services you intend to use:

```bash
cp .env.example .env
```

Start the API and the worker (RabbitMQ and Postgres/pgvector come from the Backend compose):

```bash
docker compose up --build
```

RabbitMQ management is available at `http://localhost:15672` and FastAPI at
`http://localhost:8000`.

For local Python development:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

On Windows PowerShell, activate the environment with
`.\.venv\Scripts\Activate.ps1`.

Verify the service:

```http
GET http://localhost:8000/api/v1/health
```

```json
{"status": "ok", "service": "ai-services"}
```

## Module responsibilities

- `api/`: FastAPI routing, validation, and response mapping only.
- `agents/`: LangGraph orchestration for genuinely agentic workflows.
- `chains/`: LangChain prompt-to-LLM workflows that do not require a graph.
- `retrieval/`: document loading, chunking, embedding coordination, and RAG.
- `pipelines/`: deterministic document and generation workflows.
- `services/`: application-facing AI, document, vector, and storage operations.
- `clients/`: thin integrations with OpenAI, Azure, Voyage, S3, and Backend APIs.
- `messaging/`: RabbitMQ lifecycle, serialization, publishing, and consumption.
- `workers/handlers/`: one handler per asynchronous job type.
- `schemas/`: Pydantic API, queue message, and internal data contracts.
- `core/`: environment configuration, logging, exceptions, and constants.

### Figure (STEM visual) and generation modules

- `services/figure_ir/`: structured figure descriptions ("figure IR") the AI fills
  (`models.py`), the checks a description must pass before drawing (`check.py`), the
  `figure_source` text codec (`codec.py`), family detection from the wording
  (`detect.py`), and one generic SVG renderer per family (`render_*.py`, `draw.py`,
  `labels.py`, `graph_math.py`). Rendering is deterministic and native SVG; the old
  TikZ/LaTeX renderer was removed.
- `services/stem_visual/spec_builders/`: per-domain builders of `VisualSpec` elements and
  the registry that picks one (`registry.py`).
- `services/stem_visual/template_router.py`: the single ordered list of wording
  templates; `templates/plane_construction.py` solves step-by-step plane constructions
  and `templates/figure_ir.py` draws a figure IR.
- `services/stem_visual/construction_rewriter.py`, `figure_ir_extractor.py`: optional,
  guarded LLM steps that restate an unfamiliar figure text in the solver grammar or as a
  figure IR. Only an `AIServiceError` from the LLM is absorbed (the question keeps its
  original text); deterministic failures propagate to the pipeline.
- `services/stem_visual/figure_edit_impact.py`: tells whether an edit of a question
  changes what its figure must show (redraw needed or not).
- `services/assignment_generation/curriculum/`: curriculum data per grade (knowledge
  stages and difficulty profile); a new grade is a new module here, not a pipeline change.
- `services/assignment_generation/figures/`: figure families, their examples by level and
  the claim checks every generated figure goes through; `figure_checks.py` checks the
  keyed answer of a figure question against the figure; `text_fold.py` folds Vietnamese
  text for keyword rules.
- `services/essay_grading/subjects.py`: subject detection shared by rubric generation and
  grading.

The shared runtime foundation and exam-import RabbitMQ behavior are implemented.
Provider calls and feature-specific AI logic remain explicit stage interfaces for
incremental implementation.

## Exam import development

The versioned RabbitMQ contracts, deterministic pipeline boundaries, retry/DLQ
topology, and team implementation guide for PDF/DOCX exam import are documented
in [`docs/EXAM_IMPORT_PIPELINE.md`](docs/EXAM_IMPORT_PIPELINE.md).

## Content processing (essay / sample solution)

Normalizes student answers and teacher sample solutions (`text` + attachments)
into `content/{jobId}/processed.json` for AI grading. Contract:
[`docs/CONTENT_PROCESSING.md`](docs/CONTENT_PROCESSING.md). Production path is
Backend → RabbitMQ `content.process.requested.v1`. Local HTTP debug
(`CONTENT_PROCESSING_DEBUG=true`) is documented in that file, not a Frontend API.


The five-day, three-member AI-only delivery plan is available in
[`docs/EXAM_IMPORT_5_DAY_TEAM_PLAN.md`](docs/EXAM_IMPORT_5_DAY_TEAM_PLAN.md).

Synthetic fixtures (no PII) live in `tests/fixtures/exam_import/`. Refresh them with:

```bash
python tests/fixtures/exam_import/generate_fixtures.py
```

Default tests skip live broker and paid providers:

```bash
python -m pytest -q
pytest -m requires_broker
```

Live Azure/GPT/S3 smoke (worker must already be running):

```bash
python scripts/smoke_exam_import.py
```

## Exam import with Mathpix (default) or Azure fallback

With `EXAM_IMPORT_PIPELINE_MODE=real`, the worker default OCR is **Mathpix**
(`EXAM_IMPORT_OCR_PROVIDER=mathpix`). Azure + Pix2Tex remain available behind
`EXAM_IMPORT_OCR_PROVIDER=azure` for benchmark comparison. Do not delete that path
until 20–50 real exams are measured.

| Provider | Used for | Env vars you fill |
|---|---|---|
| Mathpix `/v3/pdf` | Layout, text, formulas, tables, figures, bbox | `MATHPIX_APP_ID`, `MATHPIX_APP_KEY` |
| OpenAI | Ambiguous question structure only (GPT structured output) | `OPENAI_API_KEY`, `OPENAI_CHAT_MODEL` |
| Azure Document Intelligence | Fallback OCR when `EXAM_IMPORT_OCR_PROVIDER=azure` | `AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT`, `AZURE_DOCUMENT_INTELLIGENCE_API_KEY` |
| Pix2Tex | Fallback formula OCR on the Azure path | Installed in the **worker image**; no API key |
| S3 | Source file + preview/result + Mathpix artifacts | `AWS_*` |
| RabbitMQ | Import commands and progress/completed events | `RABBITMQ_URL` (Compose overrides this to the `rabbitmq` service) |

GPT must not solve the exam. `EXAM_IMPORT_LLM_ALLOW_ANSWER_EXTRACTION=false`
(default) strips `StructuredQuestion.answer` even if the model returns a key.

Compose defaults the worker to **fake** when `EXAM_IMPORT_PIPELINE_MODE` is unset
(`${EXAM_IMPORT_PIPELINE_MODE:-fake}`). Set `real` in `.env` only when you
intentionally want paid providers. After a real run, set it back to `fake` and
stop or recreate `ai-worker` so jobs do not keep spending tokens.

Never put real keys in git. `.env` is gitignored.

### 1. Create `.env` and fill secrets

```bash
cp .env.example .env
```

Minimum for a real exam-import job (RabbitMQ + S3 path):

```env
EXAM_IMPORT_PIPELINE_MODE=real
EXAM_IMPORT_OCR_PROVIDER=mathpix
EXAM_IMPORT_LLM_ALLOW_ANSWER_EXTRACTION=false
OPENAI_API_KEY=sk-...
OPENAI_CHAT_MODEL=gpt-4o-mini
MATHPIX_APP_ID=...
MATHPIX_APP_KEY=...
# Giá mỗi lần gọi Mathpix, tính vào điểm AI của giáo viên (0 = không tính)
MATHPIX_IMAGE_COST_USD=0.002
MATHPIX_PDF_PAGE_COST_USD=0.005
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
AWS_REGION=ap-southeast-1
AWS_S3_BUCKET=...
```

Mathpix credentials come from https://accounts.mathpix.com (app_id + app_key).

### 2. Run with Docker (recommended)

The worker image still installs LibreOffice and Pix2Tex for the Azure fallback path.
Mathpix jobs send the original PDF/DOCX/PPTX/DOC/WPD/ODT bytes to `/v3/pdf` and do
not convert with LibreOffice on the default path.

```bash
docker compose up --build
```

- API health: `http://localhost:8000/api/v1/health`
- RabbitMQ UI: `http://localhost:15672` (guest/guest)
- With `EXAM_IMPORT_PIPELINE_MODE=real` and Mathpix keys set, worker logs should include
  `ocr_provider=mathpix mathpix_configured=True openai_configured=True`

#### Quality check without S3 (Mathpix + GPT on a local file)

```bash
# .env must have EXAM_IMPORT_PIPELINE_MODE=real and Mathpix/OpenAI keys
docker compose up -d ai-worker
docker cp scripts/quality_exam_import_local.py ai_services-ai-worker-1:/tmp/quality_exam_import_local.py
docker cp path/to/exam.pdf ai_services-ai-worker-1:/tmp/exam.pdf
docker compose exec -e PYTHONPATH=/app ai-worker python /tmp/quality_exam_import_local.py /tmp/exam.pdf
# Turn real AI off when done:
#   set EXAM_IMPORT_PIPELINE_MODE=fake in .env
docker compose stop ai-worker
```

#### Full RabbitMQ path (needs `AWS_*`)

Publish an `ExamImportRequested` command to exchange `tuteclass.ai.commands`
with routing key `exam.import.requested.v1`. The source object must already
exist in the configured S3 bucket. Or use the smoke script:

```bash
python scripts/smoke_exam_import.py
```

Optional paid-provider pytest (default CI skips this):

```bash
# PowerShell
$env:EXAM_IMPORT_RUN_PROVIDER_SMOKE="1"
pytest -m requires_providers
```

To rebuild only the worker after dependency changes (for example `aiohttp`):

```bash
docker compose build ai-worker
docker compose up -d ai-worker
```

### 3. Run the worker on the host (optional)

Needs Python 3.11+, LibreOffice on `PATH` (for DOCX), and a heavy Pix2Tex install:

```bash
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install pix2tex
python -m app.worker
```

Use `EXAM_IMPORT_PIPELINE_MODE=fake` for messaging skeleton tests without providers.

### 4. Typical failures

| Log / error | What to check |
|---|---|
| `OpenAI API key is not configured` | `OPENAI_API_KEY` in `.env`, then recreate containers |
| `Mathpix is not configured` | `MATHPIX_APP_ID` and `MATHPIX_APP_KEY` in `.env`, then recreate containers |
| `Azure Document Intelligence is not configured` | Endpoint + key; no trailing path required |
| `Pix2Tex package is not installed` | You are not on `Dockerfile.worker`, or `pip install pix2tex` was skipped |
| `Pix2Tex recognizer is not configured` | Model failed to load; see worker traceback on startup |
| S3 `PermanentJobError` | Bucket, region, credentials, and object key on the command |

Essay HTTP contracts live in `app/schemas/essay_grading_http.py`; routes inject dependencies and delegate to `app/services/essay_grading/http_use_cases.py`. Student image OCR is handled by `student_ocr_service.py` with the provider-neutral `app/schemas/student_ocr.py` contract. Provider failures do not generate placeholder rubrics. See `docs/ESSAY_GRADING_RUBRIC_FRONTEND_BACKEND_CONTRACT.md` for transport and OCR integration requirements.

Retrieval uses cosine similarity plus lexical token overlap (not BM25), source
quality, and greedy method-diversity/duplicate reranking over a bounded candidate
pool. `context_budget` and `metadata_filter` in `config/retrieval.yaml` reserve
future context allocation and hierarchical filtering; they are not runtime
guarantees. Embedding transient failures allow lexical retrieval; invalid provider
credentials fail explicitly. Rubric synthesis failures propagate to HTTP/worker
handling and never produce generic checkpoints. Runtime validation logs contain
request metadata only.
