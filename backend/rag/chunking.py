import logging

def chunk_document(content: str, source_blob: str, max_chunk_size=1000, overlap=100) -> list[dict]:
    """Naively chunks text for now. Could be improved with semantic chunking."""
    logging.info(f"Chunking document {source_blob}")
    if max_chunk_size <= 0:
        raise ValueError("max_chunk_size must be greater than 0")
    if overlap < 0:
        raise ValueError("overlap must be greater than or equal to 0")
    if overlap >= max_chunk_size:
        raise ValueError("overlap must be smaller than max_chunk_size")
    
    chunks = []
    start = 0
    chunk_idx = 0
    content_length = len(content)
    
    while start < content_length:
        end = min(start + max_chunk_size, content_length)
        # If not at the end, try to find a natural break
        if end < content_length:
            break_point = content.rfind('\n', start, end)
            if break_point != -1 and break_point > start + overlap:
                end = break_point + 1
                
        chunk_text = content[start:end].strip()
        if chunk_text:
            chunks.append({
                "content": chunk_text,
                "source_blob": source_blob,
                "page_number": 1,
                "chunk_index": chunk_idx,
                "document_title": source_blob,
                "document_summary": "Extracted from " + source_blob,
                "topics": "auto-generated"
            })
            chunk_idx += 1

        if end >= content_length:
            break
        start = end - overlap
        
    return chunks
