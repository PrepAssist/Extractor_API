import os
import time
from pinecone import Pinecone
from app.config.settings import settings
from typing import List, Dict, Any, Optional

class RetrievalService:
    def __init__(self):
        self.pc = None
        self.index = None
        self.xray_index = None

    def _get_pc(self):
        if self.pc is None:
            api_key = os.environ.get("PINECONE_API_KEY") or settings.PINECONE_API_KEY
            if api_key:
                self.pc = Pinecone(api_key=api_key)
        return self.pc

    def _get_index(self):
        if self.index is None:
            pc = self._get_pc()
            if pc:
                self.index = pc.Index(settings.RAG_INDEX)
        return self.index

    def _get_xray_index(self):
        if self.xray_index is None:
            pc = self._get_pc()
            if pc:
                self.xray_index = pc.Index(settings.XRAY_INDEX)
        return self.xray_index

    def search(
        self,
        vector: List[float],
        top_k: int = 20,
        subject: Optional[str] = None,
        user_id: Optional[str] = None,
        namespace: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Queries the configured RAG Pinecone index using the provided vector.
        Returns a list of match dictionaries (including metadata and score).
        """
        index = self._get_index()
        if not index:
            print("Pinecone is not configured.")
            return []

        # EXPECTED DIMENSION VALIDATION
        if len(vector) != settings.RAG_DIMENSION:
            raise ValueError(
                f"Expected {settings.RAG_DIMENSION} dimensions for RAG Pinecone query, got {len(vector)}"
            )

        # Resolve tenant namespace
        target_namespace = namespace
        if not target_namespace:
            try:
                from app.tenancy.pinecone import namespace as get_tenant_namespace
                target_namespace = get_tenant_namespace()
            except Exception:
                target_namespace = None

        if not target_namespace:
            target_namespace = settings.RAG_NAMESPACE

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
                    namespace=target_namespace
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
                        namespace=target_namespace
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
                print(f"  - Index Used: {settings.RAG_INDEX}")
                print(f"  - Namespace: '{target_namespace}'")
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

    def search_xray(
        self,
        vector: List[float],
        top_k: int = 20,
        subject: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Queries the configured X-Ray Pinecone index using the provided vector.
        """
        index = self._get_xray_index()
        if not index:
            print("Pinecone is not configured.")
            return []

        if len(vector) != settings.XRAY_DIMENSION:
            raise ValueError(
                f"Expected {settings.XRAY_DIMENSION} dimensions for X-Ray Pinecone query, got {len(vector)}"
            )

        filter_dict = {}
        if subject:
            filter_dict["subject"] = subject.lower()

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

                if not matches and filter_dict:
                    print(f"[XRAY RETRIEVAL] Filter {filter_dict} yielded 0 matches. Falling back to unfiltered query.")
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

                print("[PINECONE XRAY RETRIEVAL LOG]")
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
                print(f"[PINECONE XRAY RETRY WARNING] Search attempt {attempt}/{max_attempts} failed: {e}")
                if attempt < max_attempts:
                    time.sleep(0.5 * attempt)

        print(f"[PINECONE FATAL ERROR] All X-Ray query attempts failed. Last error: {last_error}")
        raise last_error

retrieval_service = RetrievalService()
