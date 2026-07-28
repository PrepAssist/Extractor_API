import os
from pinecone import Pinecone
from app.config.settings import settings

_pc = None
_index = None

def get_pc():
    global _pc
    if _pc is None:
        _pc = Pinecone(api_key=os.getenv("PINECONE_API_KEY") or settings.PINECONE_API_KEY)
    return _pc

def get_index():
    global _index
    if _index is None:
        client = get_pc()
        _index = client.Index(settings.RAG_INDEX)
    return _index

class _PineconeProxy:
    def __getattr__(self, name):
        client = get_pc()
        return getattr(client, name)

pc = _PineconeProxy()

