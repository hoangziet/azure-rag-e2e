import logging
import time
from datetime import datetime, timezone
from typing import Callable

from azure.ai.documentintelligence import DocumentIntelligenceAdministrationClient
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import ServiceRequestError
from azure.storage.blob import BlobServiceClient
from azure.storage.queue import QueueClient

from backend.config import settings
from backend.rag.embeddings import get_openai_client
from backend.rag.search_index import get_index_client


HEALTH_CACHE = {
    "status": "starting",
    "checked_at": None,
    "services": {},
}


def _missing(*values: str) -> bool:
    return any(not value for value in values)


def _is_retryable_health_error(error: Exception) -> bool:
    message = str(error).lower()
    retryable_fragments = (
        "failed to resolve",
        "temporary failure in name resolution",
        "name or service not known",
        "connection reset",
        "connection aborted",
        "timed out",
        "timeout",
    )
    return isinstance(error, ServiceRequestError) or any(fragment in message for fragment in retryable_fragments)


def _check_service(name: str, check: Callable[[], str], attempts: int = 3) -> dict:
    started = time.perf_counter()
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            message = check()
            suffix = f"; recovered_after_attempt={attempt}" if attempt > 1 else ""
            return {
                "status": "ok",
                "message": f"{message}{suffix}",
                "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            }
        except Exception as e:
            last_error = e
            if attempt == attempts or not _is_retryable_health_error(e):
                break
            logging.warning(
                "Health check transient failure for %s attempt %s/%s: %s: %s",
                name,
                attempt,
                attempts,
                type(e).__name__,
                e,
            )
            time.sleep(0.4 * attempt)

    logging.warning("Health check failed for %s: %s: %s", name, type(last_error).__name__, last_error)
    return {
        "status": "error",
        "message": f"{type(last_error).__name__}: {last_error}",
        "latency_ms": round((time.perf_counter() - started) * 1000, 2),
    }


def _check_storage() -> str:
    if _missing(settings.azure_storage_connection_string):
        raise ValueError("AZURE_STORAGE_CONNECTION_STRING is not configured")

    client = BlobServiceClient.from_connection_string(
        settings.azure_storage_connection_string,
        retry_total=0,
        connection_timeout=5,
        read_timeout=5,
    )
    client.get_account_information(connection_timeout=5, read_timeout=5)

    raw_container = client.get_container_client(settings.azure_storage_raw_container)
    processed_container = client.get_container_client(settings.azure_storage_processed_container)
    if not raw_container.exists(connection_timeout=5, read_timeout=5):
        raise RuntimeError(f"container does not exist: {settings.azure_storage_raw_container}")
    if not processed_container.exists(connection_timeout=5, read_timeout=5):
        raise RuntimeError(f"container does not exist: {settings.azure_storage_processed_container}")

    return "Blob account reachable and required containers exist"


def _check_queue() -> str:
    if _missing(settings.azure_storage_connection_string, settings.azure_queue_name):
        raise ValueError("AZURE_STORAGE_CONNECTION_STRING or AZURE_QUEUE_NAME is not configured")

    client = QueueClient.from_connection_string(
        conn_str=settings.azure_storage_connection_string,
        queue_name=settings.azure_queue_name,
        retry_total=0,
        connection_timeout=5,
        read_timeout=5,
    )
    props = client.get_queue_properties(connection_timeout=5, read_timeout=5)
    return f"Queue reachable; approximate_message_count={props.approximate_message_count}"


def _check_search() -> str:
    if _missing(settings.azure_search_endpoint, settings.azure_search_api_key, settings.azure_search_index_name):
        raise ValueError("Azure AI Search endpoint, key, or index name is not configured")

    client = get_index_client()
    client.get_index(settings.azure_search_index_name, connection_timeout=5, read_timeout=5)
    return f"Search index reachable: {settings.azure_search_index_name}"


def _check_document_intelligence() -> str:
    if _missing(settings.azure_document_intelligence_endpoint, settings.azure_document_intelligence_key):
        raise ValueError("Document Intelligence endpoint or key is not configured")

    client = DocumentIntelligenceAdministrationClient(
        endpoint=settings.azure_document_intelligence_endpoint,
        credential=AzureKeyCredential(settings.azure_document_intelligence_key),
        retry_total=0,
        connection_timeout=5,
        read_timeout=5,
    )
    details = client.get_resource_details(connection_timeout=5, read_timeout=5)
    custom_document_models = getattr(details, "custom_document_models", None)
    limit = getattr(custom_document_models, "limit", None)
    count = getattr(custom_document_models, "count", None)
    if limit is not None and count is not None:
        return f"Document Intelligence reachable; custom_models={count}/{limit}"
    return "Document Intelligence reachable"


def _check_openai_embeddings() -> str:
    if _missing(
        settings.azure_openai_endpoint,
        settings.azure_openai_api_key,
        settings.azure_openai_embedding_deployment,
    ):
        raise ValueError("Azure OpenAI endpoint, key, or embedding deployment is not configured")

    client = get_openai_client()
    response = client.embeddings.create(
        input="health check",
        model=settings.azure_openai_embedding_deployment,
        timeout=10,
    )
    dimensions = len(response.data[0].embedding)
    return f"Embedding deployment reachable; dimensions={dimensions}"


def _check_openai_chat() -> str:
    if _missing(
        settings.azure_openai_endpoint,
        settings.azure_openai_api_key,
        settings.azure_openai_chat_deployment,
    ):
        raise ValueError("Azure OpenAI endpoint, key, or chat deployment is not configured")

    client = get_openai_client()
    response = client.chat.completions.create(
        model=settings.azure_openai_chat_deployment,
        messages=[
            {"role": "system", "content": "Reply with exactly: ok"},
            {"role": "user", "content": "health check"},
        ],
        temperature=0.0,
        timeout=10,
    )
    content = response.choices[0].message.content or ""
    if not content.strip():
        raise RuntimeError("chat deployment returned an empty response")
    return "Chat deployment reachable"


def run_health_checks() -> dict:
    services = {
        "storage": _check_service("storage", _check_storage),
        "queue": _check_service("queue", _check_queue),
        "azure_search": _check_service("azure_search", _check_search),
        "document_intelligence": _check_service("document_intelligence", _check_document_intelligence),
        "azure_openai_embeddings": _check_service("azure_openai_embeddings", _check_openai_embeddings),
        "azure_openai_chat": _check_service("azure_openai_chat", _check_openai_chat),
    }
    overall_status = "ok" if all(item["status"] == "ok" for item in services.values()) else "error"
    result = {
        "status": overall_status,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "services": services,
    }
    HEALTH_CACHE.clear()
    HEALTH_CACHE.update(result)
    return result


def get_health(refresh: bool = False) -> dict:
    if refresh or HEALTH_CACHE["status"] == "starting":
        return run_health_checks()
    return HEALTH_CACHE
