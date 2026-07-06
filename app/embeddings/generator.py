import warnings
from app.services.embedding_service import embedding_service

def generate_embedding(text: str):
    """
    Deprecated: Use app.services.embedding_service.embedding_service.embed_rag instead.
    """
    warnings.warn("generate_embedding is deprecated, use embedding_service.embed_rag instead.", DeprecationWarning, stacklevel=2)
    return embedding_service.embed_rag(text)
