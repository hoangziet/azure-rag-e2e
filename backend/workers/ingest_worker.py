import time
import json
import logging
from backend.rag.queue import get_queue_client
from backend.rag.ingest import process_blob
from backend.rag.search_index import create_index_if_not_exists

logging.basicConfig(level=logging.INFO)
logging.getLogger("azure").setLevel(logging.WARNING)

def main():
    logging.info("Starting Azure ingest worker")
    create_index_if_not_exists()
    while True:
        try:
            queue_client = get_queue_client()
            messages = queue_client.receive_messages(max_messages=1, visibility_timeout=300)
            for msg in messages:
                logging.info(f"Received message: {msg.content}")
                try:
                    content = json.loads(msg.content)
                    blob_name = content.get("blob_name")

                    if blob_name:
                        process_blob(blob_name)

                    queue_client.delete_message(msg.id, msg.pop_receipt)
                    logging.info(f"Processed and deleted message for {blob_name}")
                except Exception as e:
                    logging.error(f"Error processing message {msg.id}: {e}")
        except Exception as e:
            logging.error(f"Queue error: {e}")

        time.sleep(5)

if __name__ == "__main__":
    main()
