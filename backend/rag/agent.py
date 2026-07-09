import logging
import json
import re
import time
import unicodedata
from dataclasses import dataclass
from backend.config import settings
from backend.rag.retrieval import search_knowledge_base
from backend.rag.embeddings import get_openai_client
from backend.rag.search_index import get_document_chunks, list_indexed_documents

@dataclass
class QueryPlan:
    intent: str
    source_blobs: list[str] | None = None
    reason: str = ""
    response_language: str = "same as user"

def _normalize_query(query: str) -> str:
    normalized = unicodedata.normalize("NFD", query.strip().lower().replace("_", " "))
    without_marks = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    without_marks = without_marks.replace("đ", "d")
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", without_marks)).strip()

def _tokens(text: str) -> set[str]:
    return set(_normalize_query(text).split())

def _answer_document_list(query: str, response_language: str) -> tuple[str, list[str]]:
    documents = list_indexed_documents()
    return _generate_direct_answer(
        query=query,
        task="Answer the user's request by listing the indexed documents. If the list is empty, say that no indexed documents are available.",
        payload={"documents": [doc["source_blob"] for doc in documents]},
        response_language=response_language,
    )

def _find_explicit_source_blob(query: str, documents: list[dict]) -> str | None:
    query_lower = query.lower()
    for doc in documents:
        source_blob = doc["source_blob"]
        if source_blob.lower() in query_lower:
            return source_blob
    return None

def _build_document_catalog(documents: list[dict], preview_chars: int = 420) -> list[dict]:
    catalog = []
    for doc in documents:
        source_blob = doc["source_blob"]
        chunks = get_document_chunks(source_blob, limit=2)
        preview = " ".join(chunk.get("content", "") for chunk in chunks)
        catalog.append({
            "source_blob": source_blob,
            "preview": re.sub(r"\s+", " ", preview).strip()[:preview_chars],
        })
    return catalog

def _plan_with_model(query: str, history: list[dict] | None, documents: list[dict]) -> QueryPlan:
    try:
        client = get_openai_client()
        catalog = _build_document_catalog(documents)
        history_text = "\n".join(
            f"{item.get('role')}: {item.get('content')}"
            for item in (history or [])[-4:]
            if item.get("role") in {"user", "assistant"} and item.get("content")
        )

        system_prompt = """You are the planning step for a RAG assistant.
        Classify the user question and optionally select indexed documents needed to answer it.
        Use filenames, document previews, and conversation history only for planning.
        Return strict JSON with keys:
        - intent: one of greeting, document_list, document_answer, search_answer
        - source_blobs: array of exact filenames from the catalog
        - confidence: number from 0 to 1
        - reason: short string
        - response_language: the natural language or locale the assistant should use when answering
        Use document_answer when the user explicitly refers to a document, a document type, or a conversational reference that can be resolved from history/catalog.
        Use document_list when the user asks what documents/files are available.
        Use greeting only for small talk that does not require retrieval.
        Use search_answer for open factual questions that should retrieve across the corpus."""

        response = client.chat.completions.create(
            model=settings.azure_openai_chat_deployment,
            messages=[
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "question": query,
                            "recent_history": history_text,
                            "documents": catalog,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            temperature=0.0,
            response_format={"type": "json_object"},
        )
        payload = json.loads(response.choices[0].message.content)
        valid_sources = {doc["source_blob"] for doc in documents}
        intent = payload.get("intent", "search_answer")
        if intent not in {"greeting", "document_list", "document_answer", "search_answer"}:
            intent = "search_answer"
        confidence = float(payload.get("confidence", 0))
        selected = [
            source for source in payload.get("source_blobs", [])
            if source in valid_sources
        ][:3]
        reason = payload.get("reason", "dynamic query planner")
        response_language = str(payload.get("response_language") or "same as user").strip() or "same as user"
        if confidence < 0.55:
            return QueryPlan(
                intent="search_answer",
                reason=f"planner confidence too low: {confidence}",
                response_language=response_language,
            )
        if intent == "document_answer" and not selected:
            return QueryPlan(
                intent="search_answer",
                reason="planner selected no valid sources",
                response_language=response_language,
            )
        return QueryPlan(
            intent=intent,
            source_blobs=selected,
            reason=reason,
            response_language=response_language,
        )
    except Exception as e:
        logging.warning(f"Document planner failed; falling back to open retrieval: {e}")
        return QueryPlan(intent="search_answer", reason="planner unavailable")

def _plan_query(query: str, history: list[dict] | None = None) -> QueryPlan:
    documents = list_indexed_documents()
    source_blob = _find_explicit_source_blob(query, documents)
    if source_blob:
        return QueryPlan(intent="document_answer", source_blobs=[source_blob], reason="explicit filename")

    return _plan_with_model(query, history, documents)

def _extract_used_citations(answer: str, available_citations: list[str]) -> list[str]:
    used = []
    for citation in available_citations:
        if citation in answer and citation not in used:
            used.append(citation)
    return used

def _format_evidence(evidence_docs: list[dict]) -> tuple[str, list[str]]:
    evidence_text = ""
    citations = []
    for doc in evidence_docs:
        citation = f"[{doc['source_blob']}, page {doc['page_number']}, chunk {doc['chunk_index']}]"
        evidence_text += f"---\nSource: {citation}\nContent: {doc['content']}\n"
        if citation not in citations:
            citations.append(citation)
    return evidence_text, citations

def _rerank_evidence(query: str, evidence_docs: list[dict], max_chunks: int = 8) -> list[dict]:
    if max_chunks <= 0:
        return []

    if len(evidence_docs) <= max_chunks:
        return evidence_docs

    query_tokens = {token for token in _tokens(query) if len(token) > 2}
    if not query_tokens:
        return evidence_docs[:max_chunks]

    scored_docs = []
    for index, doc in enumerate(evidence_docs):
        content_tokens = _tokens(doc.get("content", ""))
        overlap = len(query_tokens & content_tokens)
        phrase_bonus = 0
        normalized_content = _normalize_query(doc.get("content", ""))
        for token in query_tokens:
            if token in normalized_content:
                phrase_bonus += 1
        score = overlap * 3 + phrase_bonus - (index * 0.01)
        scored_docs.append((score, index, doc))

    if not scored_docs or max(score for score, _, _ in scored_docs) <= 0:
        return evidence_docs[:max_chunks]

    selected = [doc for _, _, doc in sorted(scored_docs, key=lambda item: item[0], reverse=True)[:max_chunks]]
    return sorted(selected, key=lambda item: (item["page_number"], item["chunk_index"]))

def _select_evidence_for_plan(query: str, plan: QueryPlan) -> list[dict]:
    if plan.source_blobs:
        selected_docs = []
        supplemental_docs = []
        seen = set()
        for source_blob in plan.source_blobs:
            for doc in get_document_chunks(source_blob):
                key = (doc["source_blob"], doc["page_number"], doc["chunk_index"])
                if key not in seen:
                    seen.add(key)
                    selected_docs.append(doc)
        for doc in search_knowledge_base(query):
            key = (doc["source_blob"], doc["page_number"], doc["chunk_index"])
            if key not in seen:
                seen.add(key)
                supplemental_docs.append(doc)

        if len(selected_docs) <= 8:
            remaining_slots = max(0, 8 - len(selected_docs))
            return selected_docs + _rerank_evidence(query, supplemental_docs, max_chunks=remaining_slots)

        return _rerank_evidence(query, selected_docs)
    return search_knowledge_base(query)

def _generate_direct_answer(query: str, task: str, payload: dict, response_language: str) -> tuple[str, list[str]]:
    try:
        client = get_openai_client()
        system_prompt = """You are a helpful assistant for a document knowledge-base application.
        Follow the task exactly.
        Answer in the requested response language. If the requested language is "same as user", answer in the same language as the user's message unless the user asks otherwise.
        Do not include citations because no retrieval evidence is being provided for this direct response."""

        response = client.chat.completions.create(
            model=settings.azure_openai_chat_deployment,
            messages=[
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "requested_response_language": response_language,
                            "task": task,
                            "question": query,
                            "data": payload,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            temperature=0.0,
        )
        return response.choices[0].message.content, []
    except Exception as e:
        logging.error(f"Error generating direct answer: {e}")
        return "", []

def _generate_answer(
    query: str,
    evidence_text: str,
    citations: list[str],
    history: list[dict] | None = None,
    response_language: str = "same as user",
) -> tuple[str, list[str]]:
    try:
        client = get_openai_client()

        system_prompt = """You are a helpful assistant. Use only the provided evidence to answer the user's question.
        Answer in the requested response language. If the requested language is "same as user", answer in the same language as the user's message unless the user asks otherwise.
        Conversation history is only for resolving references like "that document"; never use history as evidence.
        Every factual answer that uses evidence MUST include citations in this exact format: [source_blob, page_number, chunk_index].
        Example: Azure Functions are suitable for event-driven workloads. [architecture.pdf, page 4, chunk 2]
        If the evidence is weak or irrelevant, state that you could not find the answer in the provided documents."""

        messages = [{"role": "system", "content": system_prompt}]
        for item in (history or [])[-6:]:
            role = item.get("role")
            content = item.get("content")
            if role in {"user", "assistant"} and content:
                messages.append({"role": role, "content": content})
        messages.append({
            "role": "user",
            "content": json.dumps(
                {
                    "requested_response_language": response_language,
                    "evidence": evidence_text,
                    "question": query,
                },
                ensure_ascii=False,
            ),
        })

        response = None
        for attempt in range(3):
            try:
                response = client.chat.completions.create(
                    model=settings.azure_openai_chat_deployment,
                    messages=messages,
                    temperature=0.0
                )
                break
            except Exception as e:
                if "rate_limit" not in str(e).lower() and "429" not in str(e):
                    raise
                if attempt == 2:
                    raise
                time.sleep(2 * (attempt + 1))

        answer = response.choices[0].message.content
        return answer, _extract_used_citations(answer, citations)
    except Exception as e:
        logging.error(f"Error calling OpenAI Chat: {e}")
        return "", []

def run_agent(query: str, history: list[dict] | None = None) -> tuple[str, list[str]]:
    logging.info(f"Running agent for query: {query}")

    plan = _plan_query(query, history)
    logging.info(
        "RAG query plan: intent=%s, sources=%s, response_language=%s, reason=%s",
        plan.intent,
        plan.source_blobs,
        plan.response_language,
        plan.reason,
    )

    if plan.intent == "greeting":
        return _generate_direct_answer(
            query=query,
            task="Respond naturally to the greeting and briefly mention that you can help answer questions about indexed documents.",
            payload={},
            response_language=plan.response_language,
        )

    if plan.intent == "document_list":
        return _answer_document_list(query, plan.response_language)

    evidence_docs = _select_evidence_for_plan(query, plan)
    
    if not evidence_docs:
        return _generate_direct_answer(
            query=query,
            task="Tell the user that no relevant information was found in the indexed documents.",
            payload={},
            response_language=plan.response_language,
        )
        
    evidence_text, citations = _format_evidence(evidence_docs)
    return _generate_answer(
        query=query,
        evidence_text=evidence_text,
        citations=citations,
        history=history,
        response_language=plan.response_language,
    )

def get_corpus_overview() -> dict:
    return {"documents": list_indexed_documents()}
