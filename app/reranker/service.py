from typing import List, Dict, Any

class RerankerService:
    def rerank(self, matches: List[Dict[str, Any]], top_n: int = 5) -> List[Dict[str, Any]]:
        """
        Reranks a list of Pinecone matches.
        Currently implements a simple score-based sorting mechanism with a dynamic
        threshold (relative to the top score) instead of a rigid hard cutoff,
        then truncates to top_n.
        """
        if not matches:
            return []
            
        # Ensure they are sorted by score descending
        sorted_matches = sorted(matches, key=lambda x: x.get('score', 0.0), reverse=True)
        
        # We can implement an LLM-based reranking here in the future if needed.
        # For now, we take the top_n results. We also filter out extremely low scores
        # as a baseline, but avoid the rigid 0.80 cutoff.
        
        # Example dynamic threshold: Must be within 0.15 of the best score
        best_score = sorted_matches[0].get('score', 0.0)
        dynamic_threshold = best_score - 0.15
        
        # Keep matches that are at least 0.50 absolute AND within the dynamic threshold
        filtered_matches = [
            m for m in sorted_matches
            if m.get('score', 0.0) >= 0.50 and m.get('score', 0.0) >= dynamic_threshold
        ]
        
        return filtered_matches[:top_n]

reranker_service = RerankerService()
