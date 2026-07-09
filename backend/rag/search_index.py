import logging
from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    SearchIndex,
    SimpleField,
    SearchableField,
    SearchField,
    SearchFieldDataType,
    VectorSearch,
    HnswAlgorithmConfiguration,
    VectorSearchProfile,
)
from backend.config import settings

def get_index_client():
    return SearchIndexClient(
        endpoint=settings.azure_search_endpoint,
        credential=AzureKeyCredential(settings.azure_search_api_key)
    )

def get_search_client():
    return SearchClient(
        endpoint=settings.azure_search_endpoint,
        index_name=settings.azure_search_index_name,
        credential=AzureKeyCredential(settings.azure_search_api_key)
    )

def create_index_if_not_exists():
    try:
        client = get_index_client()
        index_name = settings.azure_search_index_name
        
        try:
            client.get_index(index_name)
            logging.info(f"Index {index_name} already exists.")
            return
        except Exception:
            pass # Doesn't exist
            
        fields = [
            SimpleField(name="id", type=SearchFieldDataType.String, key=True),
            SearchableField(name="content", type=SearchFieldDataType.String, analyzer_name="en.microsoft"),
            SearchField(name="content_vector", type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                        searchable=True, vector_search_dimensions=3072, vector_search_profile_name="myHnswProfile"),
            SimpleField(name="source_blob", type=SearchFieldDataType.String, filterable=True),
            SimpleField(name="page_number", type=SearchFieldDataType.Int32, filterable=True),
            SimpleField(name="chunk_index", type=SearchFieldDataType.Int32, filterable=True),
            SearchableField(name="document_title", type=SearchFieldDataType.String, filterable=True),
            SearchableField(name="document_summary", type=SearchFieldDataType.String),
            SearchableField(name="topics", type=SearchFieldDataType.String, filterable=True),
            SimpleField(name="file_hash", type=SearchFieldDataType.String),
            SimpleField(name="last_modified", type=SearchFieldDataType.String),
            SimpleField(name="created_at", type=SearchFieldDataType.DateTimeOffset)
        ]
        
        vector_search = VectorSearch(
            algorithms=[HnswAlgorithmConfiguration(name="myHnsw")],
            profiles=[VectorSearchProfile(name="myHnswProfile", algorithm_configuration_name="myHnsw")]
        )
        
        index = SearchIndex(name=index_name, fields=fields, vector_search=vector_search)
        client.create_index(index)
        logging.info(f"Successfully created index {index_name}")
    except Exception as e:
        logging.error(f"Error creating search index: {e}")
        raise

def upsert_documents(documents: list[dict]):
    try:
        client = get_search_client()
        result = client.upload_documents(documents=documents)
        logging.info(f"Successfully upserted {len(result)} documents.")
    except Exception as e:
        logging.error(f"Error upserting documents: {e}")
        raise

def list_indexed_documents(limit: int = 1000) -> list[dict]:
    client = get_search_client()
    results = client.search(
        search_text="*",
        select=["source_blob", "document_title", "document_summary"],
        top=limit,
    )

    documents = {}
    for result in results:
        source_blob = result.get("source_blob")
        if not source_blob or source_blob in documents:
            continue
        documents[source_blob] = {
            "source_blob": source_blob,
            "document_title": result.get("document_title") or source_blob,
            "document_summary": result.get("document_summary") or "",
        }

    return sorted(documents.values(), key=lambda item: item["source_blob"].lower())

def get_document_chunks(source_blob: str, limit: int = 50) -> list[dict]:
    client = get_search_client()
    escaped_source = source_blob.replace("'", "''")
    results = client.search(
        search_text="*",
        filter=f"source_blob eq '{escaped_source}'",
        select=["id", "content", "source_blob", "page_number", "chunk_index"],
        top=limit,
    )

    chunks = []
    for result in results:
        chunks.append({
            "id": result["id"],
            "content": result["content"],
            "source_blob": result["source_blob"],
            "page_number": result["page_number"],
            "chunk_index": result["chunk_index"],
        })

    return sorted(chunks, key=lambda item: (item["page_number"], item["chunk_index"]))
