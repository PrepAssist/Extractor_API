import os
from pinecone import Pinecone
from app.config.settings import settings
from typing import List, Dict, Any, Optional

class RetrievalService:
    def __init__(self):
        self.pc = None
        self.index = None

    def _get_index(self):
        if self.index is None:
            self.api_key = os.environ.get("PINECONE_API_KEY") or settings.PINECONE_API_KEY
            if self.api_key:
                self.pc = Pinecone(api_key=self.api_key)
                self.index = self.pc.Index(settings.XRAY_INDEX)
        return self.index

    def search(self, vector: List[float], top_k: int = 20, subject: Optional[str] = None, user_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Queries the configured Pinecone index using the provided vector.
        Returns a list of match dictionaries (including metadata and score).
        """
        import time
        index = self._get_index()
        if not index:
            print("Pinecone is not configured.")
            return []

        # EXPECTED DIMENSION VALIDATION
        if len(vector) != settings.XRAY_DIMENSION:
            raise ValueError(
                f"Expected {settings.XRAY_DIMENSION} dimensions for X-Ray Pinecone query, got {len(vector)}"
            )

        filter_dict = {}
        if subject:
            filter_dict["subject"] = subject.lower()
        if user_id:
            filter_dict["userId"] = user_id

        t0 = time.perf_counter()
        max_attempts = 3
        last_error = None

        for attempt in range(1, max_attempts + 1):
            try:
                search_results = index.query(
                    vector=vector,
                    top_k=top_k,
                    include_metadata=True,
                    filter=filter_dict if filter_dict else None,
                    namespace=settings.XRAY_NAMESPACE
                )
                matches = getattr(search_results, "matches", None)
                if matches is None and isinstance(search_results, dict):
                    matches = search_results.get("matches", [])
                elif matches is None:
                    matches = []
                
                # FALLBACK: If subject-only search yielded 0 results, fall back to searching all docs (never leak cross-user)
                if not matches and filter_dict and not user_id:
                    print(f"[PINECONE RETRIEVAL] Filter {filter_dict} yielded 0 matches. Falling back to unfiltered query.")
                    fallback_results = index.query(
                        vector=vector,
                        top_k=top_k,
                        include_metadata=True,
                        namespace=settings.XRAY_NAMESPACE
                    )
                    fb_matches = getattr(fallback_results, "matches", None)
                    if fb_matches is None and isinstance(fallback_results, dict):
                        matches = fallback_results.get("matches", [])
                    elif fb_matches is not None:
                        matches = fb_matches
                    else:
                        matches = []

                duration = (time.perf_counter() - t0) * 1000

                # CENTRAL RETRIEVAL LOGGING
                print("[PINECONE RETRIEVAL LOG]")
                print(f"  - Index Used: {settings.XRAY_INDEX}")
                print(f"  - Namespace: '{settings.XRAY_NAMESPACE}'")
                print(f"  - Embedding Dimension: {len(vector)}")
                print(f"  - Top K: {top_k}")
                print(f"  - Filter Applied: {filter_dict if filter_dict else 'None'}")
                print(f"  - Retrieved Chunks: {len(matches)}")
                print(f"  - Response Time: {duration:.2f} ms")

                return matches
            except Exception as e:
                last_error = e
                print(f"[PINECONE RETRY WARNING] Search attempt {attempt}/{max_attempts} failed: {e}")
                if attempt < max_attempts:
                    time.sleep(0.5 * attempt)

        print(f"[PINECONE FATAL ERROR] All query attempts failed. Last error: {last_error}")
        raise last_error

retrieval_service = RetrievalService()
