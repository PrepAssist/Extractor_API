import os
from google import genai
from google.genai import types
from typing import List

class EmbeddingService:
    def __init__(self):
        self.api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY is missing from environment.")
            
        self.client = genai.Client(api_key=self.api_key)

    def embed(self, query: str, model_name: str = "gemini-embedding-2", dimensionality: int = 768) -> List[float]:
        """
        Calls Gemini to get vector embeddings.
        """
        try:
            response = self.client.models.embed_content(
                model=model_name,
                contents=query,
                config=types.EmbedContentConfig(output_dimensionality=dimensionality)
            )
            return response.embeddings[0].values
        except Exception as e:
            print(f"Embedding error: {e}")
            raise

embedding_service = EmbeddingService()
