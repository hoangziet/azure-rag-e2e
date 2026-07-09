# Azure RAG Agent

Azure RAG Agent is a document question-answering application built on Azure AI services. It provides a React chat UI, a FastAPI backend, an asynchronous ingestion worker, Azure AI Search retrieval, Azure OpenAI answer generation, and source citations with hover previews in the UI.

The project is designed to run against real Azure services. There is no mock mode.

## Features

- Upload PDF, TXT, and DOCX files from the React UI.
- Store raw files in Azure Blob Storage.
- Queue ingestion jobs with Azure Queue Storage.
- Extract document content with Azure Document Intelligence where applicable.
- Chunk documents, generate embeddings with Azure OpenAI, and index into Azure AI Search.
- Answer questions with a dynamic RAG planner instead of hardcoded intent rules.
- Return citations only when the answer uses retrieved evidence.
- Show citation content previews when hovering over inline citations.
- Validate Azure dependencies through a startup and runtime health check.

## Architecture

```text
React UI
  -> FastAPI backend
      -> Azure Blob Storage
      -> Azure Queue Storage
          -> ingestion worker
              -> Azure Document Intelligence / text extraction
              -> chunking
              -> Azure OpenAI embeddings
              -> Azure AI Search index

Question
  -> FastAPI /strategy
      -> dynamic query planner
      -> Azure AI Search retrieval
      -> Azure OpenAI answer generation
      -> citation filtering and citation previews
```

### End-To-End Flow

```mermaid
flowchart TD
    U[User] --> UI[React UI]

    UI -->|Upload file| API[FastAPI Backend]
    API -->|Save raw file| BLOB[Azure Blob Storage: raw]
    API -->|Enqueue job| QUEUE[Azure Queue Storage]

    WORKER[Ingestion Worker] -->|Poll message| QUEUE
    WORKER -->|Download file| BLOB
    WORKER -->|Extract content| DOCINTEL[Azure Document Intelligence]
    WORKER -->|Chunk text| CHUNK[Chunking]
    WORKER -->|Create embeddings| EMB[Azure OpenAI Embeddings]
    WORKER -->|Upsert chunks| SEARCH[Azure AI Search Index]
    WORKER -->|Save processed metadata| PROCESSED[Azure Blob Storage: processed]

    UI -->|Ask question| API
    API --> AGENT[RAG Agent]
    AGENT -->|Plan query| CHATPLAN[Azure OpenAI Chat]
    AGENT -->|Retrieve chunks| SEARCH
    AGENT -->|Generate grounded answer| CHAT[Azure OpenAI Chat]
    CHAT --> AGENT
    AGENT -->|Answer + citations + citation_details| API
    API --> UI
    UI -->|Hover citation| PREVIEW[Show chunk preview]
```

### Upload And Ingestion Flow

```mermaid
sequenceDiagram
    participant User
    participant UI as React UI
    participant API as FastAPI
    participant Blob as Azure Blob Storage
    participant Queue as Azure Queue
    participant Worker as Ingest Worker
    participant DI as Document Intelligence
    participant OpenAI as Azure OpenAI Embeddings
    participant Search as Azure AI Search

    User->>UI: Upload document
    UI->>API: POST /upload
    API->>Blob: Upload raw file
    API->>Queue: Enqueue blob_name
    API-->>UI: Uploaded

    Worker->>Queue: Poll message
    Worker->>Blob: Download raw file
    Worker->>DI: Extract text
    Worker->>Worker: Chunk document
    Worker->>OpenAI: Generate embeddings
    Worker->>Search: Upsert chunks
    Worker->>Queue: Delete message after success
```

### Chat And Citation Flow

```mermaid
sequenceDiagram
    participant User
    participant UI as React UI
    participant API as FastAPI
    participant Agent as RAG Agent
    participant Planner as Azure OpenAI Planner
    participant Search as Azure AI Search
    participant Chat as Azure OpenAI Chat

    User->>UI: Ask question
    UI->>API: POST /strategy with query and history
    API->>Agent: run_agent(query, history)

    Agent->>Planner: Classify intent, response language, and source documents
    Planner-->>Agent: QueryPlan

    alt Greeting, document list, or no evidence
        Agent->>Chat: Generate direct answer
        Chat-->>Agent: Answer without citations
    else Needs document evidence
        Agent->>Search: Retrieve relevant chunks
        Search-->>Agent: Evidence chunks
        Agent->>Chat: Generate answer using only evidence
        Chat-->>Agent: Answer with inline citations
        Agent->>Search: Fetch citation chunk details
    end

    Agent-->>API: answer, citations, citation_details
    API-->>UI: JSON response
    UI-->>User: Render answer
    User->>UI: Hover citation
    UI-->>User: Show chunk preview tooltip
```

## Repository Layout

```text
backend/
  app.py                  FastAPI routes and API response models
  health.py               Azure dependency health checks
  config.py               Environment-based application settings
  rag/                    Storage, queue, indexing, retrieval, and agent logic
  workers/ingest_worker.py Queue consumer for document ingestion

frontend/
  src/                    React upload and chat UI
  nginx.conf              Nginx static server and API proxy
  package.json            Frontend build dependencies

functions/blob_trigger/   Optional Azure Function for blob-triggered ingestion
infra/                    Terraform infrastructure
eval/                     Regression runner and example cases
docker-compose.yml        Local multi-service runtime
```

## Prerequisites

- Python 3.11
- Node.js 22, for local frontend development without Docker
- Docker and Docker Compose
- Azure CLI
- Terraform CLI
- Azure subscription with access to:
  - Azure OpenAI
  - Azure AI Search
  - Azure AI Document Intelligence
  - Azure Storage

## Provision Azure Resources

Create a local Terraform variable file from the example:

```bash
cd infra
cp terraform.tfvars.example terraform.tfvars
```

Edit `infra/terraform.tfvars` for your subscription/project settings, then provision:

```bash
terraform init
terraform plan -out=tfplan
terraform apply tfplan
```

Export the values needed by the app:

```bash
terraform output
terraform output -raw storage_account_connection_string
terraform output -raw search_service_key
terraform output -raw openai_key
terraform output -raw document_intelligence_key
```

Terraform creates local state, plan files, and provider cache directories. Those files are environment-specific and can contain sensitive data, so the repo excludes them through `.gitignore`. Recreate them locally from `infra/terraform.tfvars.example` and Terraform outputs instead of sharing them in Git.

## Configure The App

From the repository root:

```bash
cp .env.example .env
```

Fill `.env` with the Terraform outputs and deployment names:

```env
AZURE_OPENAI_API_KEY=
AZURE_OPENAI_ENDPOINT=
AZURE_OPENAI_CHAT_DEPLOYMENT=gpt-5.4
AZURE_OPENAI_EMBEDDING_DEPLOYMENT=text-embedding-3-large
AZURE_OPENAI_API_VERSION=2024-02-01

AZURE_SEARCH_ENDPOINT=
AZURE_SEARCH_API_KEY=
AZURE_SEARCH_INDEX_NAME=rag-index

AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT=
AZURE_DOCUMENT_INTELLIGENCE_KEY=

AZURE_STORAGE_CONNECTION_STRING=
AZURE_STORAGE_RAW_CONTAINER=raw
AZURE_STORAGE_PROCESSED_CONTAINER=processed
AZURE_QUEUE_NAME=ingest-jobs
```

`.env` is local runtime configuration. It is intentionally ignored by Git.

## Run With Docker Compose

Start the backend, frontend, and ingestion worker:

```bash
PYTHONNOUSERSITE=1 docker-compose up --build
```

Use `PYTHONNOUSERSITE=1` when running Docker Compose v1 on systems where user-installed Python packages conflict with the system Compose package.

Open the UI:

```text
http://localhost:9501
```

Backend API:

```text
http://localhost:8000
```

To rebuild only one service:

```bash
PYTHONNOUSERSITE=1 docker-compose up --build backend
PYTHONNOUSERSITE=1 docker-compose up --build frontend
PYTHONNOUSERSITE=1 docker-compose up --build worker
```

## Run Locally Without Docker

Install backend dependencies:

```bash
python3 -m pip install -r requirements.txt
```

Install frontend dependencies with Node.js 22:

```bash
cd frontend
npm install
cd ..
```

Use three terminals from the repository root.

Terminal 1, API:

```bash
python3 -m uvicorn backend.app:app --reload
```

Terminal 2, ingestion worker:

```bash
python3 -m backend.workers.ingest_worker
```

Terminal 3, UI:

```bash
cd frontend
npm run dev
```

## Health Check

The backend checks Azure dependencies on startup. You can also call the endpoint directly:

```bash
curl http://localhost:8000/health
```

Run a fresh check instead of using the cached startup result:

```bash
curl "http://localhost:8000/health?refresh=true"
```

Successful response shape:

```json
{
  "status": "ok",
  "checked_at": "2026-07-09T00:00:00+00:00",
  "services": {
    "storage": {"status": "ok", "message": "...", "latency_ms": 123.45},
    "queue": {"status": "ok", "message": "...", "latency_ms": 123.45},
    "azure_search": {"status": "ok", "message": "...", "latency_ms": 123.45},
    "document_intelligence": {"status": "ok", "message": "...", "latency_ms": 123.45},
    "azure_openai_embeddings": {"status": "ok", "message": "...", "latency_ms": 123.45},
    "azure_openai_chat": {"status": "ok", "message": "...", "latency_ms": 123.45}
  }
}
```

If any dependency fails, `/health` returns HTTP `503` and reports the failing service under `services`.

## Basic Usage

1. Open `http://localhost:9501`.
2. Upload a PDF, TXT, or DOCX file from the sidebar.
3. Keep the worker running until ingestion finishes.
4. Ask questions in the chat.
5. Hover over inline citations such as `[source.pdf, page 1, chunk 0]` to preview the cited chunk.

You can also query the API directly:

```bash
curl -X POST http://localhost:8000/strategy \
  -H 'Content-Type: application/json' \
  -d '{"query":"What files do you have?","history":[]}'
```

## API Reference

### `GET /health`

Checks Azure Blob Storage, Queue Storage, Azure AI Search, Azure Document Intelligence, Azure OpenAI embeddings, and Azure OpenAI chat.

### `POST /upload`

Uploads a file to the raw Blob container and enqueues an ingestion job.

Form field:

```text
file
```

### `POST /strategy`

Runs the RAG agent.

Request:

```json
{
  "query": "question",
  "history": [
    {"role": "user", "content": "previous user message"},
    {"role": "assistant", "content": "previous assistant message"}
  ]
}
```

Response:

```json
{
  "answer": "... [source.pdf, page 1, chunk 0]",
  "citations": ["[source.pdf, page 1, chunk 0]"],
  "citation_details": [
    {
      "citation": "[source.pdf, page 1, chunk 0]",
      "source_blob": "source.pdf",
      "page_number": 1,
      "chunk_index": 0,
      "content": "..."
    }
  ]
}
```

### `GET /corpus`

Lists indexed documents.

### `POST /debug/retrieval`

Runs retrieval debugging for a query.

## Regression Checks

The regression runner calls the live backend. Create a local case file based on the example:

```bash
cp eval/rag_regression_cases.example.json eval/rag_regression_cases.local.json
```

Edit the local cases for your indexed documents, then run:

```bash
python3 eval/regression.py \
  --backend-url http://localhost:8000 \
  --cases eval/rag_regression_cases.local.json
```

Keep corpus-specific regression files private if they include sensitive filenames, document text, or business data.

## Optional Azure Function

The FastAPI backend already enqueues ingestion jobs for files uploaded through `/upload`.

The Azure Function in `functions/blob_trigger/` is optional. Use it when documents are uploaded directly to the raw Blob container outside the backend and should still trigger ingestion.

For local Azure Functions development, create `functions/blob_trigger/local.settings.json` from the example file. The real settings file is local configuration and is ignored by Git.

## Commit Checklist

Before committing, verify what Git will include:

```bash
git status --short
git status --ignored --short
```

Expected local-only files include `.env`, Terraform state and plan files, `.terraform/`, Python caches, and generated local test files. These are excluded so another developer can reproduce the project from source, examples, Terraform, and their own Azure credentials.

Useful checks:

```bash
python3 - <<'PY'
from pathlib import Path
for file in ["backend/app.py", "backend/rag/agent.py"]:
    compile(Path(file).read_text(), file, "exec")
    print(file, "ok")
PY

cd frontend
npm run build
cd ..

curl "http://localhost:8000/health?refresh=true"
```

## Troubleshooting

- `docker-compose` fails with `Not supported URL scheme http+docker`: run it with `PYTHONNOUSERSITE=1`.
- `/health` returns `503`: inspect the failing service entry and verify the matching `.env` value.
- Storage resolves to the wrong host: make sure `AZURE_STORAGE_CONNECTION_STRING` is the full connection string from Terraform output.
- Azure OpenAI returns `401`: verify the endpoint, key, API version, and deployment names belong to the same Azure OpenAI resource.
- Upload succeeds but answers do not use the document: keep the worker running and check worker logs for ingestion errors.
- Azure Search schema mismatch: recreate the index or update `backend/rag/search_index.py` consistently with the deployed schema.
- Azure OpenAI returns `429`: wait and retry, reduce concurrency, or increase quota.
