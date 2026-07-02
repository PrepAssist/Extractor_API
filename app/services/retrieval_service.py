import os
from pinecone import Pinecone
from app.config.settings import settings
from typing import List, Dict, Any

class RetrievalService:
    def __init__(self):
        self.api_key = os.environ.get("PINECONE_API_KEY") or settings.PINECONE_API_KEY
        if self.api_key:
            self.pc = Pinecone(api_key=self.api_key)
            self.index = self.pc.Index(settings.PINECONE_INDEX)
        else:
            self.pc = None
            self.index = None

    def search(self, vector: List[float], top_k: int = 20) -> List[Dict[str, Any]]:
        """
        Queries the configured Pinecone index using the provided vector.
        Returns a list of match dictionaries (including metadata and score).
        """
        if not self.index:
            print("Pinecone is not configured.")
            return []
            
        try:
            search_results = self.index.query(
                vector=vector,
                top_k=top_k,
                include_metadata=True,
                namespace="demo"
            )
            return search_results.get("matches", [])
        except Exception as e:
            print(f"Error querying Pinecone: {e}")
            return []

retrieval_service = RetrievalService()
