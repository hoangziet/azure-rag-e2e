import re

from fastapi import FastAPI, UploadFile, File, Response
from pydantic import BaseModel, Field
from typing import List

from backend.health import get_health, run_health_checks
from backend.rag.agent import run_agent, get_corpus_overview
from backend.rag.queue import enqueue_job
from backend.rag.search_index import get_document_chunks
from backend.rag.storage import upload_to_blob
from backend.rag.tools import debug_retrieval as debug_retrieval_tool

app = FastAPI(title="Azure RAG Agent API")

class QueryRequest(BaseModel):
    query: str
    history: List[dict] = Field(default_factory=list)

class QueryResponse(BaseModel):
    answer: str
    citations: List[str]
    citation_details: List[dict] = Field(default_factory=list)

class DebugRequest(BaseModel):
    query: str

def build_citation_details(citations: List[str]) -> List[dict]:
    details = []
    for citation in citations:
        match = re.match(r"^\[(?P<source>.+), page (?P<page>\d+), chunk (?P<chunk>\d+)\]$", citation)
        if not match:
            continue

        source_blob = match.group("source")
        page_number = int(match.group("page"))
        chunk_index = int(match.group("chunk"))
        matching_chunk = next(
            (
                chunk for chunk in get_document_chunks(source_blob)
                if chunk.get("page_number") == page_number and chunk.get("chunk_index") == chunk_index
            ),
            None,
        )
        if not matching_chunk:
            continue

        details.append({
            "citation": citation,
            "source_blob": source_blob,
            "page_number": page_number,
            "chunk_index": chunk_index,
            "content": matching_chunk.get("content", ""),
        })
    return details

@app.on_event("startup")
def startup_health_check():
    run_health_checks()

@app.get("/health")
def health_check(response: Response, refresh: bool = False):
    health = get_health(refresh=refresh)
    if health["status"] != "ok":
        response.status_code = 503
    return health

@app.post("/upload")
async def upload_document(file: UploadFile = File(...)):
    content = await file.read()
    upload_to_blob(file.filename, content)
    enqueue_job({"blob_name": file.filename, "blob_size": len(content)})
    return {
        "status": "uploaded",
        "filename": file.filename,
        "message": "Uploaded to Azure Blob Storage and queued for ingestion",
    }

@app.post("/ingest")
async def trigger_ingestion():
    return {"status": "ready", "message": "Upload documents to enqueue Azure ingestion jobs"}

@app.post("/strategy", response_model=QueryResponse)
async def strategy(request: QueryRequest):
    answer, citations = run_agent(request.query, request.history)
    return QueryResponse(
        answer=answer,
        citations=citations,
        citation_details=build_citation_details(citations),
    )

@app.get("/corpus")
async def get_corpus():
    return {"overview": get_corpus_overview()}

@app.post("/debug/retrieval")
async def debug_retrieval(request: DebugRequest):
    results = debug_retrieval_tool(request.query)
    return {"results": results}
