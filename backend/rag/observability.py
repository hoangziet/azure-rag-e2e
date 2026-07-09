import logging

logging.basicConfig(level=logging.INFO)

def log_event(event_name: str, properties: dict):
    # TODO: Output to Application Insights / Log Analytics
    logging.info(f"{event_name}: {properties}")
