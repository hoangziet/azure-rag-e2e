import logging
import json
from azure.storage.queue import QueueClient
from backend.config import settings

def get_queue_client():
    return QueueClient.from_connection_string(
        conn_str=settings.azure_storage_connection_string,
        queue_name=settings.azure_queue_name
    )

def enqueue_job(message: dict):
    try:
        client = get_queue_client()
        client.send_message(json.dumps(message))
        logging.info(f"Successfully enqueued job: {message}")
    except Exception as e:
        logging.error(f"Error enqueueing job: {e}")
        raise
