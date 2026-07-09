import logging
import uuid
import hashlib
from datetime import datetime, timezone
import json
from backend.rag.storage import download_blob, upload_json_to_blob
from backend.rag.document_intelligence import extract_document_content
from backend.rag.chunking import chunk_document
from backend.rag.embeddings import generate_embedding
from backend.rag.search_index import upsert_documents

def process_blob(blob_name: str):
    logging.info(f"Starting ingestion for {blob_name}")
    try:
        # 1. Download
        content_bytes = download_blob(blob_name)
        
        # 2. Check hash (naive skip)
        file_hash = hashlib.md5(content_bytes).hexdigest()
        
        # 3. Parse
        text_content = extract_document_content(content_bytes, blob_name)
        
        # 4. Chunk
        chunks = chunk_document(text_content, source_blob=blob_name)
        
        # 5. Embed and prepare for Search
        search_docs = []
        for chunk in chunks:
            vector = generate_embedding(chunk["content"])
            
            doc_id = str(uuid.uuid4())
            search_docs.append({
                "id": doc_id,
                "content": chunk["content"],
                "content_vector": vector,
                "source_blob": chunk["source_blob"],
                "page_number": chunk["page_number"],
                "chunk_index": chunk["chunk_index"],
                "document_title": chunk["document_title"],
                "document_summary": chunk["document_summary"],
                "topics": chunk["topics"],
                "file_hash": file_hash,
                "last_modified": datetime.now(timezone.utc).isoformat(),
                "created_at": datetime.now(timezone.utc).isoformat()
            })
            
        # 6. Upsert to Azure AI Search
        upsert_documents(search_docs)
        
        # 7. Mark as processed
        processed_metadata = {
            "blob_name": blob_name,
            "status": "success",
            "chunks_created": len(search_docs),
            "file_hash": file_hash
        }
        upload_json_to_blob(f"{blob_name}.json", json.dumps(processed_metadata))
        
        logging.info(f"Successfully finished processing {blob_name}")
    except Exception as e:
        logging.error(f"Failed to process {blob_name}: {e}")
        raise
