import azure.functions as func
import logging
import os
from azure.storage.queue import QueueClient
import json

app = func.FunctionApp()

@app.blob_trigger(arg_name="myblob", path="raw/{name}", connection="AzureWebJobsStorage")
def blob_trigger(myblob: func.InputStream, name: str):
    logging.info(f"Python blob trigger function processed blob \n"
                 f"Name: {myblob.name}\n"
                 f"Blob Size: {myblob.length} bytes")
    
    # Enqueue a message to the ingest-jobs queue
    try:
        connection_string = os.environ.get("AzureWebJobsStorage")
        queue_name = "ingest-jobs"
        
        if not connection_string:
            logging.error("AzureWebJobsStorage connection string not found.")
            return

        queue_client = QueueClient.from_connection_string(conn_str=connection_string, queue_name=queue_name)
        
        # Create queue if it doesn't exist
        try:
            queue_client.create_queue()
        except Exception:
            pass # Already exists
            
        message = {
            "blob_name": name,
            "blob_size": myblob.length
        }
        queue_client.send_message(json.dumps(message))
        logging.info(f"Successfully enqueued job for {myblob.name}")
    except Exception as e:
        logging.error(f"Error enqueuing job: {e}")
