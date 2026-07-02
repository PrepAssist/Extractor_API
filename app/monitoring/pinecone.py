from app.observability.metrics import increment


def record():

    increment("pinecone_requests")
