from app.observability.metrics import increment


def record():

    increment("firebase_requests")
