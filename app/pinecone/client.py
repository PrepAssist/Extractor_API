import os
from pinecone import Pinecone
from app.config.settings import settings

_pc = None
_index = None

def get_index():
    global _pc, _index
    if _index is None:
        _pc = Pinecone(api_key=os.getenv("PINECONE_API_KEY") or settings.PINECONE_API_KEY)
        _index = _pc.Index(settings.RAG_INDEX)
    return _index
