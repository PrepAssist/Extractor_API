from app.pinecone.client import get_index
from app.config.settings import settings


def upload_vectors(vectors, namespace):

    for v in vectors:
        val = v.get("values")
        if val and len(val) != settings.RAG_DIMENSION:
            raise ValueError(
                f"Expected {settings.RAG_DIMENSION} dimensions for RAG upload vector, got {len(val)}"
            )

    index = get_index()
    index.upsert(
        vectors=vectors,
        namespace=namespace
    )

    return True
