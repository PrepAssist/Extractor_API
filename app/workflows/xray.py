import json_repair
from typing import Dict, Any, Optional

from app.services.embedding_service import embedding_service
from app.services.retrieval_service import retrieval_service
from app.reranker.service import reranker_service
from app.services.llm_service import llm_service
from app.services.models import GenerationRequest, LLMModel

class XRayWorkflow:
    async def execute(self, sentence: str, subject: Optional[str] = None) -> Dict[str, Any]:
        with open("xray_debug.log", "a") as f:
            f.write(f"Executing XRAY for sentence: {sentence} (subject: {subject})\n")
        print(f"\n[X-Ray Workflow] Starting processing for sentence: '{sentence[:50]}...' with subject: {subject}")
        
        import time
        t_start = time.perf_counter()

        # 1. Embedding Service
        t_embed_start = time.perf_counter()
        task_text = f"Represent this UPSC academic sentence for retrieval: {sentence}"
        import asyncio
        vector = await asyncio.to_thread(embedding_service.embed_xray, task_text)
        t_embed = (time.perf_counter() - t_embed_start) * 1000
        print(f"[X-Ray Workflow] Phase 1: Generated {len(vector)}-dimensional embedding successfully in {t_embed:.2f} ms.")
        
        # 2. Retrieval Service (Fetch Top 20)
        t_pinecone_start = time.perf_counter()
        raw_matches = await asyncio.to_thread(retrieval_service.search_xray, vector, top_k=20, subject=subject)
        t_pinecone = (time.perf_counter() - t_pinecone_start) * 1000
        print(f"[X-Ray Workflow] Phase 2: Pinecone retrieval returned {len(raw_matches)} raw matches in {t_pinecone:.2f} ms.")
        
        # 3. Reranker Service (Keep Top 5 based on dynamic relevance)
        top_matches = await asyncio.to_thread(reranker_service.rerank, raw_matches, top_n=5)
        print(f"[X-Ray Workflow] Phase 3: Reranker filtered {len(raw_matches)} down to {len(top_matches)} highly relevant matches.")
        for i, m in enumerate(top_matches):
            print(f"  -> Match {i+1} Score: {m.get('score')}")
        
        # 4. Context Builder
        if not top_matches:
            print("[X-Ray Workflow] Phase 4: No relevant context found.")
            context_string = "No relevant context found in the database."
        else:
            print("[X-Ray Workflow] Phase 4: Building context block from top matches.")
            context_string = "\n\n---\n\n".join([
                f"Document Match (Score: {m.get('score')}):\n" + 
                str(m.get('metadata', {}).get('content') or m.get('metadata', {}))
                for m in top_matches
            ])
            
        # 5. LLM Service
        role_description = "strict UPSC Professor"
        if subject:
            role_description = f"strict UPSC {subject} Professor/Specialist"

        extraction_prompt = f"""You are a {role_description}. I have a sentence extracted from a document: "{sentence}"
        
Here is the retrieved context from our verified database:
{context_string}

Analyze the sentence using the provided context from a {subject or 'UPSC'} perspective. 
If the context is missing, irrelevant, or insufficient, you MUST seamlessly fallback to your own internal UPSC expert knowledge to provide a comprehensive analysis. Do NOT output error messages or state that the context is missing.

CRITICAL QUALITY & FORMATTING RULES:
1. "deep_dive": Write a comprehensive, multi-paragraph (at least 3-4 detailed sentences) UPSC analysis explaining core conceptual depth, constitutional/policy implications, administrative relevance, and analytical breakdown. NEVER output single-word answers like "High" or generic text.
2. "history": Write 3-4 detailed sentences tracing historical evolution, background, key committee recommendations, or historical comparisons relevant to this topic.
3. "current_affairs": Write 3-4 detailed sentences providing contemporary events, news developments, government schemes, or recent metrics over the past 12-24 months.
4. "references": List 2-3 specific standard UPSC reference books, reports, or commissions (e.g. Laxmikanth, NCERT Class XI Indian Economic Development, Economic Survey, ARC Reports).
5. "prelims_practice": Generate EXACTLY 1 challenging, high-quality UPSC Prelims MCQ based on or related to this sentence topic. Format as a JSON array of 1 object, having keys: question, options (an object with keys a, b, c, d), answer, and explanation.

Generate a JSON object containing these keys:
1. "deep_dive"
2. "current_affairs"
3. "prelims_practice" (Array of 1 MCQ object)
4. "history"
5. "references"

Output ONLY raw parseable JSON without any markdown formatting or codeblocks.
"""

        print(f"[X-Ray Workflow] Phase 5: Sending context to LLM Engine (gemini-2.5-flash)...")
        req = GenerationRequest(
            prompt=extraction_prompt,
            model=LLMModel.GEMINI_FLASH,
            temperature=0.1
        )
        
        t_llm_start = time.perf_counter()
        response = await llm_service.generate(req)
        t_llm = (time.perf_counter() - t_llm_start) * 1000
        
        t_total = (time.perf_counter() - t_start) * 1000

        # Timing reports
        print("[X-RAY WORKFLOW TIMING]")
        print(f"  - Embedding Time: {t_embed:.2f} ms")
        print(f"  - Pinecone Time: {t_pinecone:.2f} ms")
        print(f"  - LLM Gen Time: {t_llm:.2f} ms")
        print(f"  - Total Workflow Time: {t_total:.2f} ms")
        
        try:
            generated_package = json_repair.loads(response.text.strip())
            
            # If the LLM returned a list (e.g. wrapped in an array), take the first object
            if isinstance(generated_package, list) and len(generated_package) > 0:
                generated_package = generated_package[0]
                
            if not isinstance(generated_package, dict):
                generated_package = {}
            
            # Check if it failed
            if isinstance(generated_package, dict) and "I couldn't find" in str(generated_package.get("deep_dive", "")):
                print("[X-Ray Workflow] Result: No context found, triggered Anti-Hallucination fallback successfully.")
                match_status = False
            else:
                print(f"[X-Ray Workflow] Result: Successfully synthesized X-Ray JSON (Match Status: {len(top_matches) > 0})")
                match_status = len(top_matches) > 0
                
            return {
                "match": match_status,
                "similarity": top_matches[0].get("score") if top_matches else 0,
                "deep_dive": generated_package.get("deep_dive", "Synthesis Failed."),
                "current_affairs": generated_package.get("current_affairs", "Synthesis Failed."),
                "prelims_practice": generated_package.get("prelims_practice", "Synthesis Failed."),
                "history": generated_package.get("history", "Synthesis Failed."),
                "references": generated_package.get("references", "Synthesis Failed.")
            }
        except Exception as e:
            print("[X-Ray Workflow] Error: Failed to parse XRay JSON:", e)
            return {
                "match": False,
                "similarity": 0,
                "deep_dive": "Synthesis Failed.",
                "current_affairs": "Synthesis Failed.",
                "prelims_practice": "Synthesis Failed.",
                "history": "Synthesis Failed.",
                "references": "Synthesis Failed."
            }

xray_workflow = XRayWorkflow()
