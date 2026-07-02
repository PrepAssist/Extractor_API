from app.pinecone.client import index


def upload_vectors(vectors, namespace):

    index.upsert(
        vectors=vectors,
        namespace=namespace
    )

    return True
