from pinecone import Pinecone

from app.config.settings import settings


_pc = None
_index = None

def get_pinecone():
    global _pc
    if _pc is None:
        _pc = Pinecone(api_key=settings.PINECONE_API_KEY)
    return _pc

def get_pinecone_index():
    global _index
    if _index is None:
        pc = get_pinecone()
        _index = pc.Index(settings.PINECONE_INDEX)
    return _index

