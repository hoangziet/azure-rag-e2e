from backend.rag.retrieval import search_knowledge_base

def search_kb(query: str, filters: dict = None, top_k: int = 5):
    return search_knowledge_base(query, top_k=top_k)

def corpus_overview():
    from backend.rag.agent import get_corpus_overview
    return get_corpus_overview()

def debug_retrieval(query: str):
    return search_kb(query)

def health_check():
    return {"status": "ok"}
