import warnings
from app.services.embedding_service import embedding_service

def embed_query(query: str) -> list[float]:
    """
    Deprecated: Use app.services.embedding_service.embedding_service.embed_rag instead.
    """
    warnings.warn("embed_query is deprecated, use embedding_service.embed_rag instead.", DeprecationWarning, stacklevel=2)
    return embedding_service.embed_rag(query)
