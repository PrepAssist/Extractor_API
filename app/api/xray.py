from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from pydantic import BaseModel
from typing import Optional
import shutil
import tempfile
import os
import hashlib
import json
import mimetypes
import re
import asyncio

from app.auth.guards import require_permission
from app.auth.scopes import Scope
from app.workflows.xray import xray_workflow
from app.api.extract import extract_file

router = APIRouter(tags=["xray"])

class XRayQueryRequest(BaseModel):
    sentence: str

@router.post("/query", dependencies=[Depends(require_permission(Scope.DOCUMENT_READ))])
async def xray_query(req: XRayQueryRequest):
    if not req.sentence:
        raise HTTPException(status_code=400, detail="Sentence not provided.")

    try:
        result = await xray_workflow.execute(req.sentence)
        return result
    except Exception as e:
        import traceback
        with open("xray_debug.log", "a") as f:
            f.write(f"Error: {e}\n{traceback.format_exc()}\n")
        print('X-Ray Workflow Error:', e)
        raise HTTPException(status_code=500, detail='Internal X-Ray Engine Failure')

XRAY_CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "cache_storage")
os.makedirs(XRAY_CACHE_DIR, exist_ok=True)

def split_into_clean_sentences(text: str) -> list:
    """Split text into full sentences while protecting abbreviations like Dr., B.R., Art., Govt., etc."""
    if not text:
        return []
    
    # Fix OCR hyphenation and line breaks BEFORE splitting
    clean_text = text.strip()
    clean_text = re.sub(r'-\s*\n\s*', '', clean_text) # Fix hyphenated words (e.g. offi-\ncer -> officer)
    
    # IMPORTANT: Preserve paragraph breaks (\n\n) but replace single \n with a space
    clean_text = re.sub(r'(?<!\n)\n(?!\n)', ' ', clean_text)
    
    # Protect common abbreviations
    protected = clean_text
    protected = re.sub(r'\bDr\.', 'Dr___DOT___', protected)
    protected = re.sub(r'\bMr\.', 'Mr___DOT___', protected)
    protected = re.sub(r'\bMrs\.', 'Mrs___DOT___', protected)
    protected = re.sub(r'\bArt\.', 'Art___DOT___', protected)
    protected = re.sub(r'\bGovt\.', 'Govt___DOT___', protected)
    protected = re.sub(r'\bNo\.', 'No___DOT___', protected)
    protected = re.sub(r'\bB\.R\.', 'B___DOT___R___DOT___', protected)
    protected = re.sub(r'\be\.g\.', 'e___DOT___g___DOT___', protected)
    protected = re.sub(r'\bi\.e\.', 'i___DOT___e___DOT___', protected)

    # Split on sentence punctuation OR paragraph boundaries (\n\n+)
    raw_splits = re.split(r'(?<=[.!?])\s+|\n\n+', protected)
    
    sentences = []
    for s in raw_splits:
        restored = s.replace('Dr___DOT___', 'Dr.').replace('Mr___DOT___', 'Mr.').replace('Mrs___DOT___', 'Mrs.').replace('Art___DOT___', 'Art.').replace('Govt___DOT___', 'Govt.').replace('No___DOT___', 'No.').replace('B___DOT___R___DOT___', 'B.R.').replace('e___DOT___g___DOT___', 'e.g.').replace('i___DOT___e___DOT___', 'i.e.').strip()
        
        # Filter out meta-lines or tiny fragments
        if len(restored) > 12:
            # Prevent OCR duplication
            if not sentences or sentences[-1].lower()[:20] != restored.lower()[:20]:
                sentences.append(restored)
            
    return sentences

@router.post("/process-file", dependencies=[Depends(require_permission(Scope.DOCUMENT_READ))])
async def xray_process_file(
    file: UploadFile = File(...),
    subject: Optional[str] = Form(None)
):
    try:
        file_bytes = await file.read()
        if not file_bytes:
            raise HTTPException(status_code=400, detail="Empty file provided.")

        # SHA-256 Server Cache Check
        file_hash = hashlib.sha256(file_bytes).hexdigest()
        cache_path = os.path.join(XRAY_CACHE_DIR, f"xray_{file_hash}_{subject or 'gen'}.json")
        if os.path.exists(cache_path):
            try:
                with open(cache_path, "r", encoding="utf-8") as f:
                    cached_result = json.load(f)
                if isinstance(cached_result, dict) and cached_result.get("sentences"):
                    print(f"[XRAY CACHE HIT] Hash {file_hash[:10]} returned.")
                    return cached_result
            except Exception as c_err:
                print(f"[XRAY CACHE READ ERROR] {c_err}")

        # Temp file save
        safe_filename = file.filename or "file.pdf"
        suffix = os.path.splitext(safe_filename)[1]
        if not suffix and file.content_type:
            suffix = mimetypes.guess_extension(file.content_type) or ""
            
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
            temp_file.write(file_bytes)
            temp_path = temp_file.name

        # Extract text via extract_file
        extracted_data = extract_file(temp_path, skip_ingestion=True)
        if os.path.exists(temp_path):
            os.unlink(temp_path)

        if isinstance(extracted_data, dict) and extracted_data.get("status") == "error":
            raise HTTPException(status_code=400, detail=extracted_data.get("message", "Extraction failed"))

        if isinstance(extracted_data, dict):
            extracted_text = extracted_data.get("plain_text") or extracted_data.get("markdown") or str(extracted_data)
        else:
            extracted_text = str(extracted_data)

        if not extracted_text or len(extracted_text.strip()) < 5:
            raise HTTPException(status_code=400, detail="Could not extract readable text from provided file.")

        # Simple deduplication (safe)
        import re
        # Only deduplicate single words to avoid ReDoS
        extracted_text = re.sub(r'\b(\w+)\s+\1\b', r'\1', extracted_text, flags=re.IGNORECASE)

        clean_sentences = split_into_clean_sentences(extracted_text)
        if not clean_sentences:
            clean_sentences = [extracted_text.strip()[:600]]

        # Identify substantive sentences (at least 8 words, not a heading) for key insights
        substantive_indices = [i for i, s in enumerate(clean_sentences) if len(s.split()) >= 8 and not s.strip().startswith('#')]
        total_substantive = len(substantive_indices)
        
        # Determine budget: At least 5, but scale up to 25% for larger texts
        yellow_budget = max(5, int(total_substantive * 0.25))
        yellow_budget = min(total_substantive, yellow_budget)
        
        # Hard cap to 8 to prevent Next.js 5-minute timeout but allow more than 5
        yellow_budget = min(yellow_budget, 8)
        
        step = max(1, total_substantive // yellow_budget) if yellow_budget > 0 else 1

        processed_sentences = []
        yellow_sentences_list = []
        yellow_indices = set()
        
        # Distribute highlights across substantive sentences
        for i in range(yellow_budget):
            if i * step < total_substantive:
                idx = substantive_indices[i * step]
                yellow_indices.add(idx)
                yellow_sentences_list.append(clean_sentences[idx])
        
        print(f"[XRAY] Identified {len(yellow_indices)} substantive yellow sentences for AI processing out of {total_substantive} total substantive.")
        
        # Create a semaphore to prevent hitting rate limits
        sem = asyncio.Semaphore(5)
        
        async def process_sentence(idx, s_text):
            if idx in yellow_indices:
                # Trigger the actual RAG engine for real specific payload!
                async with sem:
                    print(f"Triggering CrewAI X-Ray Engine for sentence {idx}...")
                    payload = await xray_workflow.execute(s_text, subject=subject)
                return {
                    "text": s_text,
                    "is_key_insight": True,
                    "type": "yellow",
                    "payload": payload
                }
            else:
                return {
                    "text": s_text,
                    "is_key_insight": False,
                    "type": "none",
                    "payload": {}
                }
                
        # Run all concurrently
        processed_sentences = await asyncio.gather(*(process_sentence(idx, s) for idx, s in enumerate(clean_sentences)))

        # Dynamically extract short blue statutory terms and definitions using Gemini
        document_title = "UPSC Document Analysis"
        dictionary_list = []
        short_blue_terms = []
        
        try:
            from google import genai
            from app.config import settings
            client = genai.Client(api_key=settings.GEMINI_API_KEY)
            
            dict_prompt = f"""You are a strict UPSC Professor.
Given this extracted document text:
---
{extracted_text[:3000]}
---
Extract the overarching document title.
Then extract exactly {yellow_budget} highly specific, rare (1-3 words) statutory/technical/political entities actually present in this text that a UPSC aspirant must know. Do NOT extract common words like 'Union', 'Ministers', 'Delhi', or names of random people. Only extract highly substantive UPSC entities.
Return ONLY a valid JSON object exactly like this, with NO markdown fences:
{{
  "document_title": "The Title",
  "dictionary": [
    {{"word": "Term1", "meaning": "Short 1 sentence UPSC definition of Term1"}},
    {{"word": "Term2", "meaning": "Short 1 sentence UPSC definition of Term2"}}
  ]
}}
"""
            from google.genai import types
            def _gen_dict():
                return client.models.generate_content(
                    model="gemini-2.5-flash",
                    contents=[dict_prompt],
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                    )
                )
            import json
            resp = await asyncio.to_thread(_gen_dict)
            raw_json = resp.text.strip()
            dict_data = json.loads(raw_json)
            document_title = dict_data.get("document_title", "UPSC Document")
            # Enforce strictly that blue highlights count <= yellow highlights count
            dictionary_list = dict_data.get("dictionary", [])[:yellow_budget]
            short_blue_terms = [d["word"] for d in dictionary_list]
        except Exception as dict_err:
            print(f"[XRAY] Dictionary extraction failed: {dict_err}")
        
        result = {}
        result["extracted_text"] = extracted_text
        result["sentences"] = processed_sentences
        result["yellow_highlights"] = yellow_sentences_list
        result["blue_highlights"] = short_blue_terms
        result["dictionary"] = dictionary_list
        result["document_title"] = document_title

        # Save to SHA-256 server cache
        try:
            with open(cache_path, "w", encoding="utf-8") as cache_file:
                json.dump(result, cache_file, ensure_ascii=False)
            print(f"[XRAY CACHE SAVE] Cached under hash {file_hash[:10]}")
        except Exception as write_err:
            print(f"[XRAY CACHE WRITE ERROR] {write_err}")

        return result

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        with open("xray_debug.log", "a") as f:
            f.write(f"Error in process-file: {e}\n{traceback.format_exc()}\n")
        print('X-Ray File Workflow Error:', e)
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="Internal X-Ray Engine Processing Failure")
