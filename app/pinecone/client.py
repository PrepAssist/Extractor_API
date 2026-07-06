import os
from pinecone import Pinecone
from app.config.settings import settings

pc = Pinecone(
    api_key=os.getenv("PINECONE_API_KEY") or settings.PINECONE_API_KEY
)

index = pc.Index(
    settings.RAG_INDEX
)
