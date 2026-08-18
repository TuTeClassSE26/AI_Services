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
business logic, chat history, and AI job state. AI Services does not connect to
the Backend PostgreSQL database; it exchanges synchronous data over internal HTTP
and asynchronous jobs through RabbitMQ.

## AI architecture

LangGraph is reserved for stateful, conditional agent orchestration such as the
Teaching Assistant. LangChain provides prompts, tools, structured-output
boundaries, and simple chains. Deterministic workflows remain pipelines, while
RAG-specific loading, chunking, and Qdrant retrieval live in `retrieval/`.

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

Start the API, worker scaffold, RabbitMQ, and Qdrant:

```bash
docker compose up --build
```

RabbitMQ management is available at `http://localhost:15672`, Qdrant at
`http://localhost:6333`, and FastAPI at `http://localhost:8000`.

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
- `clients/`: thin integrations with OpenAI, Azure, Qdrant, S3, and Backend APIs.
- `messaging/`: RabbitMQ lifecycle, serialization, publishing, and consumption.
- `workers/handlers/`: one handler per asynchronous job type.
- `schemas/`: Pydantic API, queue message, and internal data contracts.
- `core/`: environment configuration, logging, exceptions, and constants.

The shared runtime foundation and exam-import RabbitMQ behavior are implemented.
Provider calls and feature-specific AI logic remain explicit stage interfaces for
incremental implementation.

## Exam import development

The versioned RabbitMQ contracts, deterministic pipeline boundaries, retry/DLQ
topology, and team implementation guide for PDF/DOCX exam import are documented
in [`docs/EXAM_IMPORT_PIPELINE.md`](docs/EXAM_IMPORT_PIPELINE.md).

The five-day, three-member AI-only delivery plan is available in
[`docs/EXAM_IMPORT_5_DAY_TEAM_PLAN.md`](docs/EXAM_IMPORT_5_DAY_TEAM_PLAN.md).
