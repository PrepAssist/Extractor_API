import json_repair
from typing import Dict, Any

from app.services.embedding_service import embedding_service
from app.services.retrieval_service import retrieval_service
from app.reranker.service import reranker_service
from app.services.llm_service import llm_service
from app.services.models import GenerationRequest, LLMModel

class XRayWorkflow:
    async def execute(self, sentence: str) -> Dict[str, Any]:
        with open("xray_debug.log", "a") as f:
            f.write(f"Executing XRAY for sentence: {sentence}\n")
        print(f"\n[X-Ray Workflow] Starting processing for sentence: '{sentence[:50]}...'")
        
        # 1. Embedding Service
        task_text = f"Represent this UPSC academic sentence for retrieval: {sentence}"
        vector = embedding_service.embed(task_text)
        print(f"[X-Ray Workflow] Phase 1: Generated {len(vector)}-dimensional embedding successfully.")
        
        # 2. Retrieval Service (Fetch Top 20)
        raw_matches = retrieval_service.search(vector, top_k=20)
        print(f"[X-Ray Workflow] Phase 2: Pinecone retrieval returned {len(raw_matches)} raw matches.")
        
        # 3. Reranker Service (Keep Top 5 based on dynamic relevance)
        top_matches = reranker_service.rerank(raw_matches, top_n=5)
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
        extraction_prompt = f"""You are a strict UPSC Professor. I have a sentence extracted from a document: "{sentence}"
        
Here is the retrieved context from our verified database:
{context_string}

Analyze the sentence using ONLY the provided context. 
If the context is completely irrelevant and you cannot perform any analysis, you MUST output exactly: "I couldn't find relevant information in the indexed documents." for the deep_dive field.
However, if you can analyze some aspects but certain fields (like history or references) are not explicitly mentioned in the context, do NOT output a generic error. Instead, synthesize a brief, relevant academic observation or state "Not explicitly mentioned in the provided context" while maintaining a professional, analytical tone. Do NOT hallucinate external facts not supported by the context.

Generate a JSON object exactly containing these 5 string keys:
1. "deep_dive": Explain the core depth based on context.
2. "current_affairs": Provide current events linked to this based on context.
3. "prelims_practice": Create one tricky UPSC Prelims-style multiple choice question from the context.
4. "history": Provide historical background based on context.
5. "references": List standard books/reports mentioned in context.

Output ONLY raw parseable JSON without any markdown formatting or codeblocks.
"""

        print(f"[X-Ray Workflow] Phase 5: Sending context to LLM Engine (gemini-2.5-flash)...")
        req = GenerationRequest(
            prompt=extraction_prompt,
            model=LLMModel.GEMINI_FLASH,
            temperature=0.1
        )
        
        response = await llm_service.generate(req)
        
        try:
            generated_package = json_repair.loads(response.text.strip())
            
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
