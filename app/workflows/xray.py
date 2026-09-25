import asyncio
import time
import json_repair
from typing import Dict, Any, Optional

from app.services.embedding_service import embedding_service
from app.services.retrieval_service import retrieval_service
from app.reranker.service import reranker_service
from app.services.llm_service import llm_service
from app.services.models import GenerationRequest, LLMModel

class XRayWorkflow:
    async def execute(
        self, 
        sentence: str, 
        subject: Optional[str] = None,
        local_context: Optional[str] = None,
        section_heading: Optional[str] = None,
        vector: Optional[list] = None
    ) -> Dict[str, Any]:
        print(f"[X-Ray Workflow] Starting processing for sentence: '{sentence[:50]}...' with subject: {subject}, heading: {section_heading}")
        
        t_start = time.perf_counter()

        # 1. Contextualized Embedding Representation (Skip if pre-computed in batch)
        t_embed = 0.0
        if vector is None:
            t_embed_start = time.perf_counter()
            if section_heading:
                task_text = f"Represent this UPSC academic topic ({subject or 'General Studies'} - {section_heading}) for retrieval: {sentence}"
            elif local_context:
                snippet = local_context[:150].replace("\n", " ").strip()
                task_text = f"Represent this UPSC academic concept ({subject or 'General Studies'}, Context: {snippet}) for retrieval: {sentence}"
            else:
                task_text = f"Represent this UPSC academic sentence for retrieval: {sentence}"
                
            vector = await asyncio.to_thread(embedding_service.embed_xray, task_text)
            t_embed = (time.perf_counter() - t_embed_start) * 1000
            print(f"[X-Ray Workflow] Phase 1: Generated {len(vector)}-dimensional embedding successfully in {t_embed:.2f} ms.")
        else:
            print(f"[X-Ray Workflow] Phase 1: Reused batch embedding ({len(vector)} dims) [0ms overhead].")

        
        # 2. Retrieval Service (Fetch Top 10)
        t_pinecone_start = time.perf_counter()
        raw_matches = await asyncio.to_thread(retrieval_service.search_xray, vector, top_k=10, subject=subject)
        t_pinecone = (time.perf_counter() - t_pinecone_start) * 1000
        print(f"[X-Ray Workflow] Phase 2: Pinecone retrieval returned {len(raw_matches)} raw matches in {t_pinecone:.2f} ms.")
        
        # 3. Reranker Service + Strict Relevance Filter (Score >= 0.70)
        top_matches = await asyncio.to_thread(reranker_service.rerank, raw_matches, top_n=3)
        MIN_SCORE_THRESHOLD = 0.70
        strict_matches = [m for m in top_matches if (m.get('score') or 0) >= MIN_SCORE_THRESHOLD]
        print(f"[X-Ray Workflow] Phase 3: Reranker filtered {len(raw_matches)} -> {len(top_matches)} matches. Strict threshold (>= {MIN_SCORE_THRESHOLD}) retained {len(strict_matches)} relevant matches.")
        for i, m in enumerate(strict_matches):
            print(f"  -> Relevant Match {i+1} Score: {m.get('score')}")
        
        # 4. Dual-Context Builder (Local In-Document Context + High-Confidence Syllabus Matches)
        local_context_block = ""
        if local_context and local_context.strip():
            local_context_block = f"""--- LOCAL IN-DOCUMENT CONTEXT (From User's Uploaded PDF/Document) ---
{local_context.strip()[:2500]}
----------------------------------------------------------------------
"""

        pinecone_context_block = ""
        if strict_matches:
            pinecone_context_block = f"""--- HIGH-CONFIDENCE VERIFIED SYLLABUS MATCHES ---
""" + "\n\n---\n\n".join([
                f"Verified Note (Relevance: {m.get('score')}):\n" + 
                str(m.get('metadata', {}).get('content') or m.get('metadata', {}))
                for m in strict_matches
            ]) + "\n----------------------------------------------------------------------\n"
        else:
            pinecone_context_block = "No direct database vector matches met the strict relevance threshold. Rely strictly on the local document context and standard syllabus fundamentals.\n"
            
        # 5. LLM Service
        role_description = "strict UPSC Professor"
        if subject:
            role_description = f"strict UPSC {subject} Professor/Specialist"

        extraction_prompt = f"""You are a {role_description}. 

The student has highlighted the following target statement from their uploaded document:
"{sentence}"
{f'Identified Section/Heading: {section_heading}' if section_heading else ''}

{local_context_block}
{pinecone_context_block}

ANALYSIS & RELEVANCE GUIDELINES:
1. Explain and analyze the target statement by strictly grounding your understanding in the [LOCAL IN-DOCUMENT CONTEXT] from the student's document.
2. If high-confidence syllabus matches are present, synthesize them seamlessly. If not, synthesize using standard UPSC syllabus frameworks.
3. STRICT RELEVANCE RULE: Every point in your output MUST be 100% relevant to the specific topic of the target statement. Do NOT bring in unrelated historical periods, irrelevant schemes, or tangential topics.

CRITICAL QUALITY & FORMATTING RULES:
1. "deep_dive": Write a concise, high-yield analysis (3-4 dense, substantive sentences) explaining core conceptual depth, constitutional/policy implications, and administrative relevance. NEVER output generic fluff.
2. "history": Write 2-3 precise sentences tracing historical evolution, background, or key committee recommendations directly pertaining to this topic.
3. "current_affairs": Write 2-3 precise sentences providing recent contemporary developments, government initiatives, or metrics directly pertaining to this topic.
4. "references": List 2 specific standard UPSC reference books or government reports (e.g., Laxmikanth, NCERT, ARC Report, Economic Survey).
5. "prelims_practice": Generate EXACTLY 1 challenging, high-quality UPSC Prelims MCQ based directly on this topic. Format as a JSON array of 1 object with keys: question, options (an object with keys a, b, c, d), answer, and explanation.

Generate a JSON object containing these keys:
1. "deep_dive"
2. "current_affairs"
3. "prelims_practice" (Array of 1 MCQ object)
4. "history"
5. "references"

Output ONLY raw parseable JSON without any markdown formatting or codeblocks.
"""

        print(f"[X-Ray Workflow] Phase 5: Sending dual-context to LLM Engine (gemini-2.5-flash)...")
        req = GenerationRequest(
            prompt=extraction_prompt,
            model=LLMModel.GEMINI_FLASH,
            temperature=0.1,
            max_tokens=2500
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
        print(f"[X-RAY LLM RAW RESPONSE]:\n{response.text}\n")
        
        try:
            generated_package = json_repair.loads(response.text.strip())

            
            # If the LLM returned a list (e.g. wrapped in an array), take the first object
            if isinstance(generated_package, list) and len(generated_package) > 0:
                generated_package = generated_package[0]
                
            if not isinstance(generated_package, dict):
                generated_package = {}
            
            # Check if it failed
            if isinstance(generated_package, dict) and "I couldn't find" in str(generated_package.get("deep_dive", "")):
                print("[X-Ray Workflow] Result: Anti-Hallucination fallback triggered.")
                match_status = False
            else:
                print(f"[X-Ray Workflow] Result: Successfully synthesized Dual-Grounded X-Ray JSON (Strict Matches: {len(strict_matches)})")
                match_status = len(strict_matches) > 0 or bool(local_context)
                
            # Safely normalize string fields
            def _to_str(val, default=""):
                if val is None:
                    return default
                if isinstance(val, str):
                    return val
                if isinstance(val, list):
                    return "\n\n".join(str(item) for item in val)
                if isinstance(val, dict):
                    return "\n\n".join(f"{k}: {v}" for k, v in val.items())
                return str(val)

            deep_dive = _to_str(generated_package.get("deep_dive")) or "Synthesis Failed."
            current_affairs = _to_str(generated_package.get("current_affairs")) or "Synthesis Failed."
            history = _to_str(generated_package.get("history")) or "Synthesis Failed."
            prelims_practice = generated_package.get("prelims_practice")
            if isinstance(prelims_practice, dict):
                if "question" in prelims_practice or "q" in prelims_practice:
                    prelims_practice = [prelims_practice]
                elif "questions" in prelims_practice and isinstance(prelims_practice["questions"], list):
                    prelims_practice = prelims_practice["questions"]

            if isinstance(prelims_practice, list):
                import json
                prelims_str = json.dumps(prelims_practice)
            else:
                prelims_str = _to_str(prelims_practice, default="Synthesis Failed.")

            references = generated_package.get("references")
            if isinstance(references, list):
                references_str = "\n".join(str(r) for r in references)
            else:
                references_str = _to_str(references, default="Synthesis Failed.")

            return {
                "match": match_status,
                "similarity": strict_matches[0].get("score") if strict_matches else (0.85 if local_context else 0),
                "deep_dive": deep_dive,
                "current_affairs": current_affairs,
                "prelims_practice": prelims_str,
                "history": history,
                "references": references_str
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

