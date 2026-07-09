import logging
from openai import AzureOpenAI
from backend.config import settings

def get_openai_client():
    return AzureOpenAI(
        api_key=settings.azure_openai_api_key,
        api_version=settings.azure_openai_api_version,
        azure_endpoint=settings.azure_openai_endpoint
    )

def generate_embedding(text: str) -> list[float]:
    try:
        client = get_openai_client()
        response = client.embeddings.create(
            input=text,
            model=settings.azure_openai_embedding_deployment
        )
        return response.data[0].embedding
    except Exception as e:
        logging.error(f"Error generating embedding: {e}")
        raise
