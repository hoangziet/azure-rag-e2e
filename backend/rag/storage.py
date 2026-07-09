import logging
from azure.storage.blob import BlobServiceClient
from backend.config import settings

def get_blob_service_client():
    return BlobServiceClient.from_connection_string(settings.azure_storage_connection_string)

def upload_to_blob(file_name: str, file_content: bytes, container_name: str = settings.azure_storage_raw_container):
    try:
        blob_service_client = get_blob_service_client()
        container_client = blob_service_client.get_container_client(container_name)
        
        # Create container if it doesn't exist
        if not container_client.exists():
            container_client.create_container()
            
        blob_client = blob_service_client.get_blob_client(container=container_name, blob=file_name)
        blob_client.upload_blob(file_content, overwrite=True)
        logging.info(f"Successfully uploaded {file_name} to {container_name}")
    except Exception as e:
        logging.error(f"Failed to upload to blob: {e}")
        raise

def download_blob(file_name: str, container_name: str = settings.azure_storage_raw_container) -> bytes:
    try:
        blob_service_client = get_blob_service_client()
        blob_client = blob_service_client.get_blob_client(container=container_name, blob=file_name)
        return blob_client.download_blob().readall()
    except Exception as e:
        logging.error(f"Failed to download blob {file_name}: {e}")
        raise

def upload_json_to_blob(file_name: str, json_string: str, container_name: str = settings.azure_storage_processed_container):
    upload_to_blob(file_name, json_string.encode('utf-8'), container_name)
