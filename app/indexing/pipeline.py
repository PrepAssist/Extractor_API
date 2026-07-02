from app.indexing.jobs import create_job
from app.indexing.worker import process_document


def start(file_path):

    job = create_job()

    process_document(file_path)
    
    # Later, this line above will become:
    # Pub/Sub.publish(file_path)
    # without changing the API.

    return job
