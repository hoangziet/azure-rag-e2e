import logging
from pathlib import Path
from azure.core.credentials import AzureKeyCredential
from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.ai.documentintelligence.models import AnalyzeResult
from backend.config import settings

def get_di_client():
    return DocumentIntelligenceClient(
        endpoint=settings.azure_document_intelligence_endpoint,
        credential=AzureKeyCredential(settings.azure_document_intelligence_key)
    )

def extract_document_content(file_content: bytes, file_name: str = "") -> str:
    """Extracts text content using Azure AI Document Intelligence"""
    suffix = Path(file_name).suffix.lower()
    if suffix in {".txt", ".md", ".csv"}:
        return file_content.decode("utf-8", errors="replace")

    try:
        client = get_di_client()
        poller = client.begin_analyze_document(
            model_id="prebuilt-layout",
            body=file_content,
            content_type="application/octet-stream"
        )
        result: AnalyzeResult = poller.result()
        
        return result.content
    except Exception as e:
        logging.error(f"Error extracting document content: {e}")
        raise
