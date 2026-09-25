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
    subject: Optional[str] = None
    local_context: Optional[str] = None
    section_heading: Optional[str] = None

@router.post("/query", dependencies=[Depends(require_permission(Scope.DOCUMENT_READ))])
async def xray_query(req: XRayQueryRequest):
    if not req.sentence:
        raise HTTPException(status_code=400, detail="Sentence not provided.")

    try:
        result = await xray_workflow.execute(
            req.sentence,
            subject=req.subject,
            local_context=req.local_context,
            section_heading=req.section_heading
        )
        return result
    except Exception as e:
        import traceback
        print(f"[X-Ray Query Error]: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail='Internal X-Ray Engine Failure')

XRAY_CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "cache_storage")
os.makedirs(XRAY_CACHE_DIR, exist_ok=True)

def deduplicate_paragraphs(text: str) -> str:
    """Deduplicate repeated identical or near-identical paragraphs across OCR text."""
    if not text:
        return ""
    paras = text.split('\n\n')
    seen_paras = set()
    unique_paras = []
    for p in paras:
        clean_p = p.strip()
        if not clean_p:
            continue
        norm_key = re.sub(r'[^a-z0-9]', '', clean_p.lower())[:80]
        if norm_key and norm_key in seen_paras:
            continue
        if norm_key:
            seen_paras.add(norm_key)
        unique_paras.append(clean_p)
    return '\n\n'.join(unique_paras)

def split_into_clean_sentences(text: str) -> list:
    """Split text into full sentences while protecting legal citations, initials, decimals, and UPSC abbreviations."""
    if not text:
        return []
    
    clean_text = text.strip()
    
    # 1. Fix glued headers like "word### HEADING" -> "word\n\n### HEADING\n\n"
    clean_text = re.sub(r'([^\n\s])\s*#{1,6}\s*', r'\1\n\n### ', clean_text)
    
    # 2. Fix OCR hyphenation and line breaks BEFORE splitting (e.g. offi-\ncer -> officer)
    clean_text = re.sub(r'-\s*\n\s*', '', clean_text)
    
    # 3. Separate any markdown headings onto their own paragraph boundaries
    clean_text = re.sub(r'(?<!\n)(#{1,6}\s+[^\n]+)', r'\n\n\1\n\n', clean_text)
    
    # 4. Preserve paragraph breaks (\n\n+) but replace single \n with a space
    clean_text = re.sub(r'(?<!\n)\n(?!\n)', ' ', clean_text)
    
    # 5. Protect single uppercase initials (e.g., K.S., B.R., D.D., M.)
    protected = re.sub(r'\b([A-Z])\.', r'\1___DOT___', clean_text)
    
    # 6. Protect common UPSC, administrative, legal & Latin abbreviations
    abbreviations = [
        r'\bDr\.', r'\bMr\.', r'\bMrs\.', r'\bMs\.', r'\bProf\.', r'\bShri\.', r'\bSmt\.',
        r'\bGovt\.', r'\bArt\.', r'\bArts\.', r'\bSec\.', r'\bSecs\.', r'\bNo\.', r'\bNos\.',
        r'\bv\.', r'\bvs\.', r'\bRetd\.', r'\bHon\'ble\.', r'\bLt\.', r'\bGen\.', r'\bCol\.',
        r'\be\.g\.', r'\bi\.e\.', r'\betc\.', r'\bal\.', r'\bviz\.', r'\bapprox\.',
        r'\bVol\.', r'\bpp\.', r'\bp\.', r'\bpara\.', r'\bparas\.', r'\bcl\.', r'\bcls\.'
    ]
    for abbr in abbreviations:
        protected = re.sub(abbr, lambda m: m.group(0).replace('.', '___DOT___'), protected, flags=re.IGNORECASE)

    # 7. Protect decimals like 41.5%, 3.14, 2.5 lakh
    protected = re.sub(r'(\d+)\.(\d+)', r'\1___DECIMAL___\2', protected)

    # 8. Split on sentence punctuation (. ! ?) followed by space OR on paragraph boundaries (\n\n+)
    raw_splits = re.split(r'(?<=[.!?])\s+|\n\n+', protected)
    
    sentences = []
    seen_hashes = set()
    for s in raw_splits:
        restored = s.replace('___DOT___', '.').replace('___DECIMAL___', '.').strip()
        
        # Strip leading markdown header hashes so sentences never have raw "### " text
        restored = re.sub(r'^#{1,6}\s*', '', restored).strip()
        
        # Strip any rogue consecutive hashes stuck inside words
        restored = re.sub(r'#{2,}', '', restored).strip()
        
        # Filter out meta-lines or tiny fragments (< 15 characters)
        if len(restored) >= 15:
            norm_key = re.sub(r'[^a-z0-9]', '', restored.lower())[:80]
            if norm_key and norm_key not in seen_hashes:
                seen_hashes.add(norm_key)
                sentences.append(restored)
            
    return sentences


def find_nearest_heading(sentences: list, idx: int) -> Optional[str]:
    """Search backwards from idx to locate the nearest chapter/section heading."""
    for i in range(idx, -1, -1):
        s = sentences[i].strip()
        if s.startswith('#'):
            return s.lstrip('#').strip()
        if len(s) < 80 and not s.endswith('.') and (s.isupper() or s.istitle()):
            return s
    return None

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
            extracted_text = extracted_data.get("markdown") or extracted_data.get("plain_text") or str(extracted_data)
        else:
            extracted_text = str(extracted_data)

        if not extracted_text or len(extracted_text.strip()) < 5:
            raise HTTPException(status_code=400, detail="Could not extract readable text from provided file.")

        # Deduplicate repeated paragraphs across OCR text
        extracted_text = deduplicate_paragraphs(extracted_text)
        # Fix glued or inline ### headings in extracted_text
        extracted_text = re.sub(r'([^\n\s])\s*#{1,6}\s*', r'\1\n\n### ', extracted_text)
        extracted_text = re.sub(r'(?<!\n)(#{1,6}\s+[^\n]+)', r'\n\n\1\n\n', extracted_text)
        extracted_text = re.sub(r'#{2,}', '', extracted_text)

        clean_sentences = split_into_clean_sentences(extracted_text)
        if not clean_sentences:
            clean_sentences = [extracted_text.strip()[:600]]

        # Identify substantive sentences for key insights
        substantive_indices = [i for i, s in enumerate(clean_sentences) if len(s.split()) >= 8 and not s.strip().startswith('#')]
        if not substantive_indices:
            substantive_indices = [i for i, s in enumerate(clean_sentences) if len(s.split()) >= 4 and not s.strip().startswith('#')]
        if not substantive_indices:
            substantive_indices = list(range(len(clean_sentences)))
            
        total_substantive = len(substantive_indices)
        
        # User Rule: Minimum 5 Yellow highlights & minimum 5 Blue dictionary terms (when substantive content >= 6)
        # Blue highlights must strictly be LESS THAN Yellow highlights (blue_budget < yellow_budget).
        if total_substantive >= 6:
            # Scale proportionally: 20% of content, minimum 6 (so blue can be >= 5 while blue < yellow)
            yellow_budget = min(max(6, int(total_substantive * 0.20)), min(25, total_substantive))
            blue_budget = min(max(5, int(yellow_budget * 0.80)), yellow_budget - 1)
        elif total_substantive == 5:
            yellow_budget = 5
            blue_budget = 4
        elif total_substantive > 1:
            yellow_budget = total_substantive
            blue_budget = max(1, total_substantive - 1)
        else:
            yellow_budget = total_substantive
            blue_budget = 1

        step = total_substantive / yellow_budget if yellow_budget > 0 else 1
        yellow_sentences_list = []
        yellow_indices = []
        for i in range(yellow_budget):
            pos = min(int(i * step), total_substantive - 1)
            idx = substantive_indices[pos]
            if idx not in yellow_indices:
                yellow_indices.append(idx)
                yellow_sentences_list.append(clean_sentences[idx])
        
        # Backfill if any index collision
        if len(yellow_indices) < yellow_budget:
            for idx in substantive_indices:
                if idx not in yellow_indices:
                    yellow_indices.append(idx)
                    yellow_sentences_list.append(clean_sentences[idx])
                    if len(yellow_indices) >= yellow_budget:
                        break
        
        yellow_indices_set = set(yellow_indices)
        print(f"[XRAY] Processing {len(yellow_indices)} focused yellow sentences (Budget: {yellow_budget}) and {blue_budget} blue terms.")

        # Batch compute embeddings for all yellow sentences in ONE fast API request
        embedding_queries = []
        sentence_meta = {}
        for idx in yellow_indices:
            window_start = max(0, idx - 3)
            window_end = min(len(clean_sentences), idx + 4)
            local_window = " ".join(clean_sentences[window_start:window_end])
            heading = find_nearest_heading(clean_sentences, idx)
            if heading:
                q = f"Subject: {subject or 'General Studies'} - {heading}. Topic: {clean_sentences[idx]}"
            else:
                snippet = local_window[:150].replace("\n", " ").strip()
                q = f"Subject: {subject or 'General Studies'}, Context: {snippet}. Topic: {clean_sentences[idx]}"
            embedding_queries.append(q)
            sentence_meta[idx] = {
                "local_window": local_window,
                "heading": heading
            }

        # Single batch embedding call
        batch_vectors = []
        try:
            from app.services.embedding_service import embedding_service
            batch_vectors = await asyncio.to_thread(embedding_service.embed_batch_xray, embedding_queries)
            print(f"[XRAY] Batch vector embedding computed in 1 single call for {len(batch_vectors)} sentences.")
        except Exception as e:
            print(f"[XRAY] Batch embedding fallback: {e}")
            batch_vectors = [None] * len(yellow_indices)

        # Map vectors by sentence idx
        vector_map = {idx: batch_vectors[i] if i < len(batch_vectors) else None for i, idx in enumerate(yellow_indices)}

        # Semaphore for parallel workflow tasks
        sem = asyncio.Semaphore(5)

        async def process_sentence(idx, s_text):
            if idx in yellow_indices_set:
                meta = sentence_meta.get(idx, {})
                local_window = meta.get("local_window")
                heading = meta.get("heading")
                vec = vector_map.get(idx)

                async with sem:
                    payload = await xray_workflow.execute(
                        s_text, 
                        subject=subject,
                        local_context=local_window,
                        section_heading=heading,
                        vector=vec
                    )
                return {
                    "text": s_text,
                    "is_key_insight": True,
                    "type": "yellow",
                    "section_heading": heading,
                    "payload": payload
                }
            else:
                return {
                    "text": s_text,
                    "is_key_insight": False,
                    "type": "none",
                    "payload": {}
                }

        # Async dictionary extraction task (runs in parallel with sentence RAG)
        async def extract_dictionary():
            try:
                from app.services.llm_service import _get_genai_client
                import json_repair
                client = _get_genai_client()
                if not client:
                    return {}
                
                num_terms = max(blue_budget, 5) if total_substantive >= 6 else blue_budget
                dict_prompt = f"""You are a strict UPSC Professor.
Given this extracted document text:
---
{extracted_text[:5000]}
---
Extract the overarching document title.
Then extract exactly {num_terms} highly specific, rare (1-3 words) statutory/technical/political entities actually present in this text that a UPSC aspirant must know. Only extract substantive UPSC entities directly from this text. Do NOT include generic words.
Return ONLY valid JSON matching this schema:
{{
  "document_title": "The Title",
  "dictionary": [
    {{"word": "Term1", "meaning": "Short 1 sentence UPSC definition of Term1"}},
    {{"word": "Term2", "meaning": "Short 1 sentence UPSC definition of Term2"}}
  ]
}}
"""
                from app.services.llm_service import get_safe_genai_config
                cfg = get_safe_genai_config(temperature=0.1, max_output_tokens=2500, response_mime_type="application/json")
                def _call():
                    return client.models.generate_content(
                        model="gemini-2.5-flash",
                        contents=[dict_prompt],
                        config=cfg
                    )
                resp = await asyncio.to_thread(_call)
                raw_json = resp.text.strip()
                d_data = json_repair.loads(raw_json)
                if isinstance(d_data, dict):
                    return d_data
                return {}
            except Exception as e:
                print(f"[XRAY] Dictionary extraction error: {e}")
                return {}

        # Run sentence processing AND dictionary extraction concurrently
        sentence_tasks = [process_sentence(idx, s) for idx, s in enumerate(clean_sentences)]
        results = await asyncio.gather(
            asyncio.gather(*sentence_tasks),
            extract_dictionary()
        )
        
        processed_sentences = results[0]
        dict_data = results[1] if isinstance(results[1], dict) else {}

        document_title = dict_data.get("document_title", "UPSC Document Analysis")
        raw_dict_list = dict_data.get("dictionary", [])
        
        seen_words = set()
        clean_dictionary = []
        for d in raw_dict_list:
            if isinstance(d, dict) and d.get("word") and d.get("meaning"):
                w = d["word"].strip()
                if w.lower() not in seen_words and len(w) >= 2:
                    seen_words.add(w.lower())
                    clean_dictionary.append({"word": w, "meaning": d["meaning"].strip()})
                    if len(clean_dictionary) >= blue_budget:
                        break
        
        # Enforce blue highlights count is strictly less than yellow highlights count
        max_allowed_blue = max(1, len(yellow_sentences_list) - 1) if len(yellow_sentences_list) > 1 else 1
        dictionary_list = clean_dictionary[:max_allowed_blue]
        short_blue_terms = [d.get("word") for d in dictionary_list if isinstance(d, dict) and d.get("word")]
        
        result = {}
        result["extracted_text"] = extracted_text
        result["sentences"] = processed_sentences
        result["yellow_highlights"] = yellow_sentences_list
        result["blue_highlights"] = short_blue_terms
        result["dictionary"] = dictionary_list
        result["document_title"] = document_title

        # Atomic SHA-256 server cache save (prevents concurrent read-write corruption)
        try:
            import time
            temp_cache_path = cache_path + f".tmp_{os.getpid()}_{hashlib.md5(str(time.time()).encode()).hexdigest()[:6]}"
            with open(temp_cache_path, "w", encoding="utf-8") as cache_file:
                json.dump(result, cache_file, ensure_ascii=False)
            os.replace(temp_cache_path, cache_path)
            print(f"[XRAY CACHE SAVE] Cached under hash {file_hash[:10]}")
        except Exception as write_err:
            print(f"[XRAY CACHE WRITE ERROR] {write_err}")

        return result

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"[X-Ray File Workflow Error]: {e}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="Internal X-Ray Engine Processing Failure")
