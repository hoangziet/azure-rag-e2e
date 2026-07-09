import logging
from azure.search.documents.models import VectorizedQuery
from backend.rag.search_index import get_search_client, run_search_operation
from backend.rag.embeddings import generate_embedding

def search_knowledge_base(query: str, top_k: int = 8) -> list[dict]:
    try:
        query_vector = generate_embedding(query)

        def operation():
            client = get_search_client()
            vector_query = VectorizedQuery(
                vector=query_vector,
                k_nearest_neighbors=top_k,
                fields="content_vector"
            )

            results = client.search(
                search_text=query,
                vector_queries=[vector_query],
                select=["id", "content", "source_blob", "page_number", "chunk_index"],
                top=top_k
            )

            docs = []
            seen = set()
            for result in results:
                doc_key = result["id"]
                if doc_key in seen:
                    continue
                seen.add(doc_key)
                docs.append({
                    "id": result["id"],
                    "content": result["content"],
                    "source_blob": result["source_blob"],
                    "page_number": result["page_number"],
                    "chunk_index": result["chunk_index"],
                    "score": result["@search.score"]
                })
            return docs

        return run_search_operation("search_knowledge_base", operation)
    except Exception as e:
        logging.error(f"Error searching knowledge base: {e}")
        raise
