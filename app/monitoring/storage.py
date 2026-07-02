from app.observability.metrics import increment


def record():

    increment("storage_requests")
