from app.pinecone.client import get_index
from app.config.settings import settings


def search_vectors(

    vector,

    namespace,

    top_k=10

):

    if len(vector) != settings.RAG_DIMENSION:
        raise ValueError(
            f"Expected {settings.RAG_DIMENSION} dimensions for RAG search vector, got {len(vector)}"
        )

    index = get_index()
    results = index.query(

        vector=vector,

        top_k=top_k,

        include_metadata=True,

        namespace=namespace

    )

    return results
