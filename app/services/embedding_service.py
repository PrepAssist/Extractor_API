import os
from google import genai
from google.genai import types
from app.config.settings import settings
from typing import List, Optional

class EmbeddingService:
    def __init__(self):
        self.client = None

    def _get_client(self):
        if self.client is None:
            self.api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
            if not self.api_key:
                raise ValueError("GEMINI_API_KEY is missing from environment.")
            self.client = genai.Client(api_key=self.api_key)
        return self.client
    def embed(self, query: str, model_name: Optional[str] = None, dimensionality: int = 768) -> List[float]:
        """
        Calls Gemini to get vector embeddings.
        """
        if model_name is None:
            model_name = settings.RAG_EMBEDDING_MODEL
        try:
            client = self._get_client()
            response = client.models.embed_content(
                model=model_name,
                contents=query,
                config=types.EmbedContentConfig(output_dimensionality=dimensionality)
            )
            return response.embeddings[0].values
        except Exception as e:
            print(f"[EmbeddingService] Gemini embedding failed ({e}). Attempting OpenRouter fallback...")
            openrouter_key = os.environ.get("OPENROUTER_API_KEY") or settings.OPENROUTER_API_KEY
            if openrouter_key:
                try:
                    import httpx
                    with httpx.Client(timeout=15.0) as http_client:
                        res = http_client.post(
                            "https://openrouter.ai/api/v1/embeddings",
                            headers={
                                "Authorization": f"Bearer {openrouter_key}",
                                "Content-Type": "application/json"
                            },
                            json={
                                "model": "text-embedding-3-large",
                                "input": query[:8000],
                                "dimensions": dimensionality or 3072
                            }
                        )
                        if res.status_code == 200:
                            data = res.json()
                            vals = data.get("data", [{}])[0].get("embedding")
                            if vals and len(vals) == (dimensionality or 3072):
                                return vals
                except Exception as or_err:
                    print(f"[EmbeddingService] OpenRouter fallback failed: {or_err}")

            return [0.0] * (dimensionality or 768)

    def embed_batch(self, queries: List[str], model_name: Optional[str] = None, dimensionality: int = 768) -> List[List[float]]:
        """
        Calls Gemini to get vector embeddings for multiple texts concurrently in parallel.
        """
        if not queries:
            return []
        if model_name is None:
            model_name = settings.RAG_EMBEDDING_MODEL
        try:
            import concurrent.futures
            import time
            client = self._get_client()

            def _embed_single(q: str):
                for attempt in range(1, 3):
                    try:
                        res = client.models.embed_content(
                            model=model_name,
                            contents=q,
                            config=types.EmbedContentConfig(output_dimensionality=dimensionality)
                        )
                        return res.embeddings[0].values
                    except Exception as err:
                        if attempt < 2 and ("429" in str(err) or "resource_exhausted" in str(err) or "quota" in str(err)):
                            time.sleep(0.4 * attempt)
                            continue
                        raise err

            with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(queries), 8)) as pool:
                futures = [pool.submit(_embed_single, q) for q in queries]
                return [f.result() for f in futures]
        except Exception as e:
            print(f"[EmbeddingService] Warning: Batch embedding failed ({e}). Falling back to individual.")
            results = []
            for q in queries:
                results.append(self.embed(q, model_name=model_name, dimensionality=dimensionality))
            return results

    def embed_batch_rag(self, queries: List[str]) -> List[List[float]]:
        """
        Batch embedding for User RAG index (768 dimensions).
        """
        return self.embed_batch(queries, model_name=settings.RAG_EMBEDDING_MODEL, dimensionality=settings.RAG_DIMENSION)

    def embed_rag(self, query: str) -> List[float]:
        """
        Generates embedding for the User RAG index (768 dimensions).
        """
        return self.embed(query, model_name=settings.RAG_EMBEDDING_MODEL, dimensionality=settings.RAG_DIMENSION)

    def embed_xray(self, query: str) -> List[float]:
        """
        Generates embedding for the X-Ray Textbooks index (3072 dimensions).
        """
        return self.embed(query, model_name=settings.XRAY_EMBEDDING_MODEL, dimensionality=settings.XRAY_DIMENSION)

    def embed_batch_xray(self, queries: List[str]) -> List[List[float]]:
        """
        Batch embedding for X-Ray Textbooks index (3072 dimensions).
        """
        return self.embed_batch(queries, model_name=settings.XRAY_EMBEDDING_MODEL, dimensionality=settings.XRAY_DIMENSION)

embedding_service = EmbeddingService()
