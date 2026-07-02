from app.observability.metrics import increment


def record():

    increment("gemini_requests")
