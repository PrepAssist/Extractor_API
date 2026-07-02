import uuid


def create_job():

    return {

        "jobId": str(uuid.uuid4()),

        "status": "queued"

    }
