import warnings
from app.pinecone.search import search_vectors

def search(
    vector,
    namespace,
    top_k=20
):
    """
    Deprecated: Use app.pinecone.search.search_vectors instead.
    """
    warnings.warn("search in app.retrieval.pinecone_search is deprecated, use search_vectors instead.", DeprecationWarning, stacklevel=2)
    return search_vectors(vector, namespace, top_k=top_k)
