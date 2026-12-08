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

from app.parsers.image import clean_ocr_hallucinations

XRAY_CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "cache_storage")
os.makedirs(XRAY_CACHE_DIR, exist_ok=True)

def deduplicate_paragraphs(text: str) -> str:
    """Deduplicate repeated identical or near-identical paragraphs and strip OCR repetition loops."""
    if not text:
        return ""
    text = clean_ocr_hallucinations(text)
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

def is_metadata_or_masthead(text: str) -> bool:
    """Detect if a line is a newspaper/document masthead, publication metadata, or header/footer snippet."""
    if not text:
        return True
    
    clean_all = re.sub(r'[\*\#\_]+', ' ', text.strip()).strip()
    clean_lower = clean_all.lower()

    # 1. Standalone short page numbers (e.g., "Page 1 of 24", "Page 5", "1 of 12", "Pages: 24", "02")
    if re.search(r'^(?:page\s*\d+(\s*(?:of|\/)\s*\d+)?|\d+\s*(?:of|\/)\s*\d+|\d+\s*pages?|\d{1,3})$', clean_lower):
        return True

    # 2. Standalone date lines (e.g., "Saturday, September 28, 2026", "September 28, 2024")
    clean_date = re.sub(r'[\*\#\_\-\,\.]+', ' ', text.strip()).strip().lower()
    if re.search(r'^(?:(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\s+)?(?:january|february|march|april|may|june|july|august|september|october|november|december|\d{1,2})\s+(?:(?:january|february|march|april|may|june|july|august|september|october|november|december|\d{1,2})\s+)?\d{4}$', clean_date):
        return True

    # 3. Standalone publication/copyright lines, social media banners & archive/wire indicators
    if re.search(r'\b(?:printed\s*(?:and|&)?\s*published\s*by|all\s*rights\s*reserved|copyright\s*©?|epaper\.|from\s+(?:ht|toi|the\s+hindu)?\s*archives|page\s+one\s+plus|press\s*trust\s*of\s*india|reuters|pti|ani|ians|afp|bloomberg|short\s*takes|quote\s*of\s*the\s*day|the\s+publishers\s+permit|permit\s+sharing\s+of\s+the\s+e-?paper|follow\s+us\s+on|app\s+available\s+on|read\s+to\s+lead)\b', clean_lower):
        return True

    # 3. Known major newspaper publication headers
    newspaper_names = [
        r'\bhindustan\s+times\b',
        r'\btimes\s+of\s+india\b',
        r'\bthe\s+hindu\b',
        r'\bindian\s+express\b',
        r'\beconomic\s+times\b',
        r'\blivemint\b',
        r'\bdainik\s+bhaskar\b',
        r'\bdainik\s+jagran\b',
        r'\bht\s+archives\b',
        r'\bpage\s+one\s+plus\b',
        r'\borissapost\b',
        r'\bbusiness\s+standard\b',
        r'\bfinancial\s+express\b',
        r'\bdeccan\s+herald\b',
        r'\bthe\s+tribune\b',
        r'\bfree\s+press\s+journal\b',
        r'\bfpj\b',
        r'\bthe\s+statesman\b',
        r'\bthe\s+pioneer\b'
    ]
    if any(re.search(np, clean_lower) for np in newspaper_names):
        if len(clean_all.split()) <= 20:
            return True
        if re.search(r'\b(?:delhi|mumbai|chennai|kolkata|bhubaneswar|pune|indore|bhopal|nashik|konkan|edition|page|pages|saturday|sunday|monday|tuesday|wednesday|thursday|friday|january|february|march|april|may|june|july|august|september|october|november|december|\d{4})\b', clean_lower):
            return True

    # 4. Direct newspaper masthead indicator tokens
    meta_indicators = [
        r'\bvol(?:ume)?\.?\s*(?:[ivxlcdm]+|\d+)',         # VOL. 186, Volume 12, VOL. CLXXXVI
        r'\bno\.?\s*(?:[ivxlcdm]+|\d+)',                 # NO. 200, No. 12, NO. CXCIV
        r'\brni\s*(?:no\.?)?\s*[\w\/\-]+',                # RNI No. 504/57
        r'\bregd\.?\s*(?:no\.?)?\s*[\w\-\/]+',            # Regd. No. DL-33004
        r'\b\d+\s*pages?\b',                              # 24 PAGES, 16 pages
        r'(?:[₹\$£€]|rs\.?|inr)\s*\d+(?:\.\d{2})?',       # ₹ 10.00, Rs. 5
        r'\b(?:epaper|edition|circulated|air\s*surcharge)\b', # epaper, new delhi edition
        r'\b(?:printed\s*(?:and|&)?\s*published\s*by)\b', # Printed and published by
        r'\b(?:page\s*\d+\s*(?:of|\/)\s*\d+)\b',          # Page 1 of 24
        r'\bpage\s+one\s+plus\b',
        r'\bp\d+\b',                                      # P11, P1, P24
        r'\b(?:all\s*rights\s*reserved|copyright\s*©?)\b', # Copyright notices
        r'\b(?:press\s*information\s*bureau|pib\s*delhi)\b'
    ]
    
    match_count = sum(1 for pattern in meta_indicators if re.search(pattern, clean_lower))
    if match_count >= 2:
        return True
        
    # If 1 meta indicator matches and line is short (< 40 chars) or has structural delimiters
    if match_count >= 1:
        if len(clean_all) < 40 or clean_all.count('|') >= 1 or clean_all.count('•') >= 1 or clean_all.count('—') >= 1 or clean_all.count('/') >= 1:
            return True
        
    # Multiple delimiter segments characteristic of newspaper masthead bars (e.g., "CITY | DATE | PAGES | PRICE")
    if clean_all.count('|') >= 2 or clean_all.count('•') >= 2:
        return True

    # 5. Financial market ticker tape bars (e.g., "SENSEX: 36,594 NIFTY: 10,768 HANG SENG: 25,737 BRENT: $41.89")
    if ('sensex' in clean_lower or 'nifty' in clean_lower) and ('hang seng' in clean_lower or 'nikkei' in clean_lower or 'brent' in clean_lower or 'gold' in clean_lower or 'ftse' in clean_lower):
        return True

    return False

def strip_masthead_lines(text: str) -> str:
    """Strip newspaper mastheads, date lines, publication metadata line by line."""
    if not text:
        return ""
    lines = text.split('\n')
    cleaned = []
    for l in lines:
        clean_l = re.sub(r'[\*\#\_]+', ' ', l.strip()).strip()
        cl = clean_l.lower()
        if not cl:
            continue
        # Specific fast checks for newspaper domains & masthead lines
        if re.search(r'\b(?:hindustantimes\.com|epaper\.|timesofindia|thehindu|financialexpress\.com|livemint\.com|indianexpress)\b', cl):
            continue
        if re.search(r'\b(?:first\s+voice\.?\s*last\s+word|read\s+to\s+lead|all\s+rights\s+reserved|rni\s+no|postal\s+regn|vol\.?\s*[ivxlcdm\d]+|pages?\s*\(in)\b', cl):
            continue
        if re.search(r'^(?:(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\s*,\s*)?(?:january|february|march|april|may|june|july|august|september|october|november|december|\d{1,2})\s+\d{1,2},?\s+\d{4}', cl):
            continue
        if re.search(r'^(?:new\s+delhi|delhi|mumbai|bengaluru|chennai|kolkata|hyderabad|ahmedabad|chandigarh|pune|noida|gurugram)(?:\s*[\/\-]\s*\w+)?$', cl):
            continue
        if re.search(r'^(?:sensex|nifty|gold|brent)\b', cl):
            continue
        if is_metadata_or_masthead(l):
            continue
        cleaned.append(l)
    return '\n'.join(cleaned)

def split_into_clean_sentences(text: str) -> list:
    """Split text into full sentences while protecting legal citations, initials, decimals, and UPSC abbreviations."""
    if not text:
        return []
    
    clean_text = strip_masthead_lines(text.strip())
    
    # 0. Strip markdown image tags & captions (e.g. ![caption](url) or *(Image of ...)*)
    clean_text = re.sub(r'!\[.*?\](?:\(.*?\))?', '', clean_text)
    clean_text = re.sub(r'[\*\_\-]*\((?:image|photo|pic|figure|caption)[^\)]*\)[\*\_\-]*', '', clean_text, flags=re.IGNORECASE)
    
    # 1. Normalize CRLF and strip trailing/leading spaces around newlines
    clean_text = re.sub(r'\r\n', '\n', clean_text)
    clean_text = re.sub(r'[ \t]*\n[ \t]*', '\n', clean_text)
    
    # 2. Fix glued headers like "word### HEADING" -> "word\n\n### HEADING\n\n"
    clean_text = re.sub(r'([^\n\s])\s*#{1,6}\s*', r'\1\n\n### ', clean_text)
    
    # 3. Separate any standalone bold headings onto their own paragraph boundaries
    clean_text = re.sub(r'(?<!\n)(\*\*[^\n\*\#]{4,80}\*\*)', r'\n\n\1\n\n', clean_text)
    
    # 4. Fix OCR hyphenation and line breaks BEFORE splitting (e.g. offi-\ncer -> officer)
    clean_text = re.sub(r'-\s*\n\s*', '', clean_text)
    
    # 5. Separate any markdown headings onto their own paragraph boundaries
    clean_text = re.sub(r'(?<!\n)(#{1,6}\s+[^\n]+)', r'\n\n\1\n\n', clean_text)
    
    # 6. Collapse 2 or more newlines to \n\n
    clean_text = re.sub(r'\n{2,}', '\n\n', clean_text)
    
    # 7. Preserve paragraph breaks (\n\n+) but replace single \n with a space
    clean_text = re.sub(r'(?<!\n)\n(?!\n)', ' ', clean_text)
    
    # 8. Protect single uppercase initials (e.g., K.S., B.R., D.D., M., P.T.)
    protected = re.sub(r'\b([A-Z])\.', r'\1___DOT___', clean_text)
    
    # 9. Protect common UPSC, administrative, legal & Latin abbreviations
    abbreviations = [
        r'\bDr\.', r'\bMr\.', r'\bMrs\.', r'\bMs\.', r'\bProf\.', r'\bShri\.', r'\bSmt\.',
        r'\bGovt\.', r'\bArt\.', r'\bArts\.', r'\bSec\.', r'\bSecs\.', r'\bNo\.', r'\bNos\.',
        r'\bv\.', r'\bvs\.', r'\bRetd\.', r'\bHon\'ble\.', r'\bLt\.', r'\bGen\.', r'\bCol\.',
        r'\be\.g\.', r'\bi\.e\.', r'\betc\.', r'\bal\.', r'\bviz\.', r'\bapprox\.',
        r'\bVol\.', r'\bpp\.', r'\bp\.', r'\bpara\.', r'\bparas\.', r'\bcl\.', r'\bcls\.'
    ]
    for abbr in abbreviations:
        protected = re.sub(abbr, lambda m: m.group(0).replace('.', '___DOT___'), protected, flags=re.IGNORECASE)

    # 10. Protect decimals like 41.5%, 3.14, 2.5 lakh
    protected = re.sub(r'(\d+)\.(\d+)', r'\1___DECIMAL___\2', protected)

    # 11. Split on sentence punctuation (. ! ?) followed by space OR on paragraph boundaries (\n\n+)
    raw_splits = re.split(r'(?<=[.!?][\"\'”’\)])\s+|(?<=[.!?])\s+|\n\n+', protected)
    
    sentences = []
    seen_hashes = set()
    for s in raw_splits:
        restored = s.replace('___DOT___', '.').replace('___DECIMAL___', '.').strip()
        
        # Strip leading bullet/dash markers, markdown header hashes, bold/italic formatting
        restored = re.sub(r'^[\*\#\_\-\•\s]+|[\*\#\_\-\s]+$', '', restored).strip()
        
        # Strip any rogue consecutive hashes stuck inside words
        restored = re.sub(r'#{2,}', '', restored).strip()

        # Filter out meta-lines, mastheads, or tiny fragments (< 15 characters)
        if len(restored) >= 15 and not is_metadata_or_masthead(restored):
            norm_key = re.sub(r'[^a-z0-9]', '', restored.lower())[:80]
            if norm_key and norm_key not in seen_hashes:
                seen_hashes.add(norm_key)
                sentences.append(restored)
            
    return sentences


def find_nearest_heading(sentences: list, idx: int) -> Optional[str]:
    """Search backwards up to 3 sentences from idx to locate the nearest chapter/section heading."""
    max_lookback = max(0, idx - 3)
    for i in range(idx, max_lookback - 1, -1):
        s = sentences[i].strip()
        if s.startswith('#'):
            clean_h = s.lstrip('#').strip()
            if not is_metadata_or_masthead(clean_h) and len(clean_h.split()) >= 2:
                return clean_h
        if 15 <= len(s) < 80 and not s.endswith('.') and (s.isupper() or s.istitle() or re.match(r'^\d+[\.\)]\s+[A-Z]', s)):
            if not is_metadata_or_masthead(s) and len(s.split()) >= 2:
                return s
    return None

@router.post("/process-file", dependencies=[Depends(require_permission(Scope.DOCUMENT_READ))])
async def xray_process_file(
    file: UploadFile = File(...),
    subject: Optional[str] = Form(None),
    pages: Optional[str] = Form(None),
    force_refresh: Optional[str] = Form(None)
):
    try:
        file_bytes = await file.read()
        if not file_bytes:
            raise HTTPException(status_code=400, detail="Empty file provided.")

        # SHA-256 Server Cache Check
        file_hash = hashlib.sha256(file_bytes).hexdigest()
        subj_raw = (subject or 'gen').strip()
        subj_hash = hashlib.sha256(subj_raw.encode()).hexdigest()[:10]
        clean_subj = re.sub(r'[^a-zA-Z0-9_\-]', '_', subj_raw)[:20]
        cache_slug = f"xray_{file_hash}_{clean_subj}_{subj_hash}"
        if pages and pages.strip():
            page_hash = hashlib.sha256(pages.strip().encode()).hexdigest()[:10]
            clean_p = re.sub(r'[^a-zA-Z0-9_\-]', '_', pages.strip())[:20]
            cache_slug += f"_p{clean_p}_{page_hash}"
        cache_path = os.path.join(XRAY_CACHE_DIR, f"{cache_slug}.json")
        is_force = str(force_refresh or "").lower() in ["true", "1", "yes"]

        if os.path.exists(cache_path) and not is_force:
            try:
                with open(cache_path, "r", encoding="utf-8") as f:
                    cached_result = json.load(f)
                if isinstance(cached_result, dict) and cached_result.get("sentences"):
                    # Validate cached payload integrity (reject old buggy caches with synthesis failure or mastheads)
                    is_valid_cache = True
                    for s_item in cached_result.get("sentences", []):
                        if s_item.get("is_key_insight"):
                            p = s_item.get("payload", {})
                            if "synthesis failed" in str(p.get("deep_dive", "")).lower() or is_metadata_or_masthead(s_item.get("text", "")):
                                is_valid_cache = False
                                break
                    if is_valid_cache:
                        print(f"[XRAY CACHE HIT] Hash {file_hash[:10]} returned.")
                        return cached_result
                    else:
                        print(f"[XRAY CACHE INVALIDATED] Stale/invalid cache found under {file_hash[:10]}, reprocessing fresh.")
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

        # Slicing target pages for PDF if requested
        if suffix.lower() == ".pdf" and pages and pages.strip():
            pdf_doc = None
            sliced_temp = None
            try:
                import fitz
                pdf_doc = fitz.open(temp_path)
                total_p = pdf_doc.page_count
                selected_pages = set()
                for part in pages.strip().split(','):
                    part = part.strip()
                    if not part:
                        continue
                    if '-' in part:
                        bounds = part.split('-')
                        if len(bounds) == 2:
                            try:
                                s_p = int(bounds[0].strip())
                                e_p = int(bounds[1].strip())
                                s_p = max(1, s_p)
                                e_p = min(total_p, e_p)
                                if s_p <= e_p:
                                    for p_num in range(s_p, e_p + 1):
                                        selected_pages.add(p_num - 1)
                            except ValueError:
                                pass
                    else:
                        try:
                            p_num = int(part)
                            if 1 <= p_num <= total_p:
                                selected_pages.add(p_num - 1)
                        except ValueError:
                            pass
                sorted_page_list = sorted(list(selected_pages))
                if sorted_page_list:
                    pdf_doc.select(sorted_page_list)
                    sliced_temp = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
                    pdf_doc.save(sliced_temp.name)
                    pdf_doc.close()
                    pdf_doc = None
                    try:
                        os.unlink(temp_path)
                    except OSError:
                        pass
                    temp_path = sliced_temp.name
                else:
                    if os.path.exists(temp_path):
                        os.unlink(temp_path)
                    raise HTTPException(status_code=400, detail="Requested page selection contains no valid pages for this document.")
            except HTTPException:
                raise
            except Exception as slice_err:
                print(f"[XRAY PAGE SLICE ERROR] {slice_err}")
                if os.path.exists(temp_path):
                    os.unlink(temp_path)
                if sliced_temp and os.path.exists(sliced_temp.name):
                    try:
                        os.unlink(sliced_temp.name)
                    except OSError:
                        pass
                raise HTTPException(status_code=400, detail=f"Failed to process requested pages: {slice_err}")
            finally:
                if pdf_doc:
                    try:
                        pdf_doc.close()
                    except Exception:
                        pass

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
        substantive_indices = [i for i, s in enumerate(clean_sentences) if len(s.split()) >= 8 and not s.strip().startswith('#') and not is_metadata_or_masthead(s)]
        if not substantive_indices:
            substantive_indices = [i for i, s in enumerate(clean_sentences) if len(s.split()) >= 4 and not s.strip().startswith('#') and not is_metadata_or_masthead(s)]
        if not substantive_indices:
            substantive_indices = [i for i, s in enumerate(clean_sentences) if not is_metadata_or_masthead(s)]
        if not substantive_indices:
            substantive_indices = list(range(len(clean_sentences)))
            
        total_substantive = len(substantive_indices)
        
        # User Rule: Strictly minimum 5 Yellow highlights & minimum 5 Blue dictionary terms
        # Hierarchy: Yellow count >= Blue count at all times (blue_budget <= yellow_budget)
        if total_substantive >= 5:
            yellow_budget = min(max(5, int(total_substantive * 0.20)), min(25, total_substantive))
            blue_budget = min(max(5, int(yellow_budget * 0.80)), yellow_budget)
        elif total_substantive > 1:
            yellow_budget = total_substantive
            blue_budget = min(yellow_budget, max(1, total_substantive))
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
                
                subj_label = (subject or "General Studies").capitalize()
                num_terms = max(blue_budget, 5) if total_substantive >= 6 else blue_budget
                dict_prompt = f"""You are a strict UPSC {subj_label} Professor.
Given this extracted document text:
---
{extracted_text[:5000]}
---
Extract the overarching academic topic, primary headline, or document title (e.g. 'Chandrayaan-3 Lunar South Pole Landing' or 'National Disaster Mitigation Framework' rather than just a generic newspaper name).
Then extract exactly {num_terms} highly specific, rare SINGLE-WORD (strictly 1 single word each, NEVER multi-word phrases) vocabulary/statutory/technical words actually present in this text that a UPSC aspirant studying {subj_label} must know (e.g. 'deputation', 'grant', 'moratorium', 'sovereignty', 'disinvestment', 'prerogative', 'contempt'). Do NOT extract multi-word names or phrases.
Return ONLY valid JSON matching this schema:
{{
  "document_title": "The Academic Title / Headline",
  "dictionary": [
    {{"word": "SingleWord1", "meaning": "Short 1 sentence UPSC definition of SingleWord1 in the context of {subj_label}"}},
    {{"word": "SingleWord2", "meaning": "Short 1 sentence UPSC definition of SingleWord2 in the context of {subj_label}"}}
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
                # Strictly enforce single-word only (no multi-word phrases)
                if len(w.split()) == 1 and len(w) >= 3 and w.lower() not in seen_words:
                    seen_words.add(w.lower())
                    clean_dictionary.append({"word": w, "meaning": d["meaning"].strip()})
                    if len(clean_dictionary) >= blue_budget:
                        break
        
        # Enforce blue highlights count is strictly less than yellow highlights count
        max_allowed_blue = len(yellow_sentences_list)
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
