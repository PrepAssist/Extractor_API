from fastapi import APIRouter, UploadFile, File, HTTPException, Form
from typing import Optional
import asyncio
import hashlib
import json
import os
import math
import re
import httpx
import base64
import fitz  # PyMuPDF
import mammoth
import io
from google import genai
from google.genai import types as genai_types
from datetime import datetime
from pydantic import BaseModel, Field
from app.firebase.firestore import db
from app.firebase.storage import bucket
from app.config.settings import settings
import uuid
import mimetypes
from app.utils import clean_newspaper_text, score_and_filter_upsc_content
from app.constants.prompts import (
    get_study_notes_extraction_prompt,
    get_pdf_general_extraction_prompt,
    get_current_affairs_prompt,
    get_pdf_segregation_prompt,
    HANDWRITTEN_NOTES_EXTRACTION_PROMPT,
    OPENROUTER_FALLBACK_SYSTEM_PROMPT,
)


def extract_raw_docx_text(buffer: bytes) -> str:
    docx_file = io.BytesIO(buffer)
    result = mammoth.extract_raw_text(docx_file)
    return result.value


# Keys that identify book front-matter / table-of-contents content which must NEVER
# be included in study notes regardless of what the AI returns.
_FRONT_MATTER_KEYS = {
    'about the author', 'about author', 'preface', 'foreword', 'introduction to the book',
    'table of contents', 'contents', 'new chapters', 'new appendices',
    'changes in this edition', 'year-wise break-up', 'year wise break up',
    'year-wise break up', 'year-wise breakup', 'acknowledgements', 'acknowledgment',
    'bibliography', 'index', 'appendix', 'appendices', 'new appendices and chapters',
    'publisher', 'copyright', 'isbn', 'edition', 'printed by', 'dedication',
    'preface to the', 'note to the', 'prologue', 'epilogue',
}

def _is_front_matter_key(key: str) -> bool:
    k = key.lower().strip()
    return any(fm in k for fm in _FRONT_MATTER_KEYS)

def format_json_val_to_markdown(val, depth: int = 0) -> str:
    """Recursively converts nested JSON dicts/lists or stringified Python dicts into clean Markdown text.
    Front-matter keys (About the Author, Preface, Appendices etc.) are silently discarded."""
    if isinstance(val, str):
        trimmed = val.strip()
        if (trimmed.startswith('{') and trimmed.endswith('}')) or (trimmed.startswith('[') and trimmed.endswith(']')):
            try:
                import json_repair
                parsed_val = json_repair.loads(trimmed)
                if isinstance(parsed_val, (dict, list)):
                    return format_json_val_to_markdown(parsed_val, depth=depth)
            except Exception:
                pass
        return trimmed
    elif isinstance(val, list):
        items = []
        for item in val:
            # Skip list items that are themselves front-matter dicts (Year: 1993, Marks: 89)
            if isinstance(item, dict) and all(k.lower() in ('year', 'marks', 'questions', 'no', 'number') for k in item.keys()):
                continue
            formatted_item = format_json_val_to_markdown(item, depth=depth + 1)
            clean_item = formatted_item.lstrip('- ').strip()
            if clean_item:
                items.append(f"- {clean_item}")
        return "\n".join(items)
    elif isinstance(val, dict):
        lines = []
        for k, v in val.items():
            str_k = str(k).strip()

            # HARD FILTER: skip any front-matter keys at any depth
            if _is_front_matter_key(str_k):
                print(f"[FORMAT FILTER] Skipping front-matter key: '{str_k}'")
                continue

            if str_k.lower() in ('notes', 'study_notes', 'description') and isinstance(v, (list, str)):
                lines.append(format_json_val_to_markdown(v, depth=depth))
                continue

            if depth == 0:
                # Top-level major section header
                formatted_sub = format_json_val_to_markdown(v, depth=depth + 1)
                if formatted_sub.strip():
                    lines.append(f"### {str_k}\n\n{formatted_sub}")
            else:
                # Nested attributes: format as inline bold bullet points to prevent heading overcrowding
                if isinstance(v, (dict, list)):
                    formatted_sub = format_json_val_to_markdown(v, depth=depth + 1)
                    if formatted_sub.strip():
                        lines.append(f"**{str_k}:**\n{formatted_sub}")
                else:
                    clean_v = str(v).strip()
                    if clean_v:
                        lines.append(f"- **{str_k}:** {clean_v}")
        return "\n\n".join(lines)
    else:
        return str(val)

router = APIRouter(prefix="/extract/advanced", tags=["Advanced Extraction"])

def update_job_progress(job_id: Optional[str], progress: int, status: str, state: str = "Extracting", extracted_text: Optional[str] = None, chunks: Optional[dict] = None, extracted_title: Optional[str] = None):
    if not job_id or not db:
        return
    try:
        update_data = {
            "progress": progress,
            "status": status,
            "state": state,
            "schemaVersion": 1,
            "updatedAt": datetime.utcnow().isoformat()
        }
        if extracted_text is not None:
            update_data["extracted_text"] = extracted_text
        if chunks is not None:
            update_data["chunks"] = chunks
        if extracted_title is not None:
            update_data["extracted_title"] = extracted_title
            update_data["title"] = extracted_title
            
        db.collection("extraction_jobs").document(job_id).set(update_data, merge=True)
    except Exception as e:
        print(f"[Progress Update Failed] {e}")

async def cleanup_job(job_id: Optional[str]):
    """Background task to delete the extraction_job document after a generous delay so slow networks across India can finish reading it."""
    if not job_id or not db:
        return
    try:
        await asyncio.sleep(180) # 3 minutes grace period for slow networks
        await asyncio.to_thread(lambda: db.collection("extraction_jobs").document(job_id).delete())
        print(f"[Cleanup] Deleted extraction_jobs/{job_id}")
    except Exception as e:
        print(f"[Cleanup Failed] Could not delete job {job_id}: {e}")

class OCRRequest(BaseModel):
    base64Image: str
    jobId: Optional[str] = None
    noteId: Optional[str] = None

class NewspaperRequest(BaseModel):
    fileUrl: str
    provider: str

def complete_note_extraction(note_id: Optional[str], text: str, title: Optional[str] = None):
    if not note_id or not db:
        return
    try:
        update_data = {
            "content": text,
            "isExtracting": False
        }
        if title:
            update_data["title"] = title
        db.collection("cloud_notes").document(note_id).update(update_data)
    except Exception as e:
        print(f"[Note Update Failed] {e}")

def get_pdf_hash(buffer: bytes) -> str:
    return hashlib.sha256(buffer).hexdigest()

def extract_raw_text(buffer: bytes) -> str:
    doc = fitz.open(stream=buffer, filetype="pdf")
    text_parts = []
    for i, page in enumerate(doc):
        try:
            t = page.get_text("text")
            if t:
                text_parts.append(t)
        except Exception as page_err:
            print(f"[PyMuPDF Page {i+1} Extract Warning] {page_err}")
    doc.close()
    return "\n\n".join(text_parts)

async def get_pdf_cache(buffer: bytes, cache_type: str):
    if not db:
        return None
    try:
        file_hash = get_pdf_hash(buffer)
        doc_snap = await asyncio.to_thread(lambda: db.collection("pdf_cache").document(file_hash).get())
        if doc_snap.exists:
            data = doc_snap.to_dict()
            return data.get(cache_type)
    except Exception as e:
        print(f"[Cache Read Error] {e}")
    return None

async def set_pdf_cache(buffer: bytes, cache_type: str, payload: dict | str):
    if not db:
        return
    try:
        file_hash = get_pdf_hash(buffer)
        doc_ref = db.collection("pdf_cache").document(file_hash)
        await asyncio.to_thread(lambda: doc_ref.set({
            cache_type: payload,
            "hash": file_hash
        }, merge=True))
    except Exception as e:
        print(f"[Cache Write Error] {e}")


try:
    import json_repair as _json_repair
    _HAS_JSON_REPAIR = True
except ImportError:
    _HAS_JSON_REPAIR = False


def map_key_to_allowed_subject(key: str, valid_subjects: list) -> Optional[str]:
    key_clean = key.strip().lower()
    # 1. Exact match (case-insensitive)
    for s in valid_subjects:
        if key_clean == s.strip().lower():
            return s
            
    # 2. Substring match
    for s in valid_subjects:
        s_clean = s.strip().lower()
        if s_clean in key_clean or key_clean in s_clean:
            return s
            
    # 3. Keyword mapping fallback
    keywords = {
        "Economy": ["economic", "economy", "fiscal", "inflation", "banking", "finance", "gdp", "budget", "taxation", "trade"],
        "Polity": ["polity", "constitution", "governance", "parliament", "judiciary", "rights", "law", "article", "amendment"],
        "History": ["history", "historical", "ancient", "medieval", "modern", "freedom", "british", "empire", "dynasty"],
        "Geography": ["geography", "geographic", "climate", "monsoon", "river", "soil", "map", "ocean", "atmosphere"],
        "Environment": ["environment", "ecology", "biodiversity", "climate change", "pollution", "forest", "wildlife", "conservation"],
        "Science and Technology": ["science", "technology", "tech", "space", "biotech", "ai", "physics", "chemistry", "biology", "defense"],
        "Art & Culture": ["art", "culture", "heritage", "monument", "dance", "music", "temple", "architecture", "painting"],
        "Current Affairs": ["current", "affairs", "news", "event", "summit", "scheme", "policy", "index"]
    }
    for s in valid_subjects:
        for kw in keywords.get(s, []):
            if kw in key_clean:
                return s
                
    return None

async def process_chunk(chunk_text: str, index: int, api_key: str, allowed_subjects_str: str = None):
    # Keep each chunk small so Gemini output doesn't get truncated mid-JSON
    # 25K chars produces ~6-8K token responses — safely within the 8192 token output limit
    allowed_list = allowed_subjects_str if allowed_subjects_str else '"Geography", "History", "Art & Culture", "Economy", "Environment", "Polity", "Science and Technology"'
    prompt = get_study_notes_extraction_prompt(chunk_text, index, allowed_list)
    prompt += """

CRITICAL HEADING AND CONTENT BALANCE INSTRUCTIONS:
1. DO NOT OVER-HEADER THE DOCUMENT: Do NOT create a new header (## or ###) every 1-2 sentences. Avoid turning every numbered point (like 1.1, 1.2, 1.3) into a separate massive heading.
2. CONTINUOUS EXHAUSTIVE PROSE: Group related concepts together into rich, comprehensive, textbook-style explanatory paragraphs under broad thematic sections (e.g. ## Constitutional Framework & Institutional Mechanics).
3. USE INLINE HIGHLIGHTS: For sub-topics and landmark cases, use bold inline lead-ins (e.g. **Maneka Gandhi v. Union of India (1978):** Explanation...) within well-developed paragraphs rather than creating endless fragmented headers.
4. TEXT-TO-HEADER RATIO: The notes MUST be 80%+ rich, substantive explanatory paragraphs and text, NOT a thin skeleton of headers."""

    result_text = ""
    try:
        client = genai.Client(api_key=api_key)
        response = await asyncio.wait_for(
            client.aio.models.generate_content(
                model='gemini-2.5-flash',
                contents=prompt,
                config=genai_types.GenerateContentConfig(
                    max_output_tokens=8192,
                    response_mime_type="application/json"
                )
            ),
            timeout=60.0
        )
        result_text = response.text.strip() if response.text else ""
    except Exception as gError:
        print(f"Gemini Chunk {index + 1} Failed: {gError}. Initiating OpenRouter Fallback...")
        openrouter_key = getattr(settings, "OPENROUTER_API_KEY", None) or os.environ.get("OPENROUTER_API_KEY")
        if openrouter_key:
            try:
                async with httpx.AsyncClient() as http_or:
                    or_resp = await http_or.post(
                        "https://openrouter.ai/api/v1/chat/completions",
                        headers={"Authorization": f"Bearer {openrouter_key}"},
                        json={
                            "model": "openai/gpt-4o-mini",
                            "response_format": {"type": "json_object"},
                            "messages": [
                                {"role": "system", "content": OPENROUTER_FALLBACK_SYSTEM_PROMPT},
                                {"role": "user", "content": prompt}
                            ]
                        },
                        timeout=60.0
                    )
                    if or_resp.status_code == 200:
                        or_data = or_resp.json()
                        result_text = or_data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
            except Exception as or_err:
                print(f"OpenRouter Fallback Failed for Chunk {index + 1}: {or_err}")

    if not result_text:
        return {}

    try:
        import re
        result_text = re.sub(r'^```(?:json)?\s*', '', result_text)
        result_text = re.sub(r'\s*```$', '', result_text).strip()

        if _HAS_JSON_REPAIR:
            parsed = _json_repair.loads(result_text)
        else:
            parsed = json.loads(result_text)

        if isinstance(parsed, dict):
            if allowed_subjects_str:
                valid_subjects = [s.strip().strip('"').strip("'") for s in allowed_subjects_str.split(",") if s.strip()]
            else:
                valid_subjects = ["Geography", "History", "Art & Culture", "Economy", "Environment", "Polity", "Science and Technology", "Current Affairs"]
            
            sanitized = {}
            for raw_k, val in parsed.items():
                if not val or not str(val).strip():
                    continue
                matched_subject = map_key_to_allowed_subject(raw_k, valid_subjects)
                if not matched_subject:
                    # Skip unmapped non-syllabus metadata (prefaces, publisher notes, etc.)
                    continue
                
                formatted_val = format_json_val_to_markdown(val)
                
                # Last-resort guard: if the formatted value still looks like a raw Python/JSON dict
                # (e.g. starts with { or [), convert it one more time or skip it
                stripped_check = formatted_val.strip()
                if stripped_check.startswith('{') or stripped_check.startswith('['):
                    try:
                        import json_repair as _jr
                        re_parsed = _jr.loads(stripped_check)
                        formatted_val = format_json_val_to_markdown(re_parsed)
                    except Exception:
                        # Cannot recover — skip this value entirely
                        print(f"[WARN] Chunk {index+1}: Discarding unformattable raw dict value for key '{raw_k}'")
                        continue

                if matched_subject not in sanitized:
                    sanitized[matched_subject] = formatted_val
                else:
                    sanitized[matched_subject] += "\n\n" + formatted_val
            return sanitized

        print(f"Chunk {index + 1} returned non-dict: {type(parsed)}")
        return {}
    except Exception as e:
        print(f"Chunk {index + 1} JSON parsing failed: {type(e).__name__}: {e}")
        return {}


def derive_ai_note_title(filename: str, markdown_content: str) -> str:
    """
    Extracts a clean, academic, professional UPSC note title from markdown content or filename.
    """
    if markdown_content:
        for line in markdown_content.splitlines():
            line = line.strip()
            if line.startswith("# ") or line.startswith("## ") or line.startswith("### "):
                clean = re.sub(r"^#{1,3}\s+", "", line).strip()
                clean = re.sub(r"^(?:\d+[\.\)]\s*|[A-Z][\.\)]\s*|Chapter\s+\d+[:\-]?\s*|Part\s+[IVXLCDM]+[:\-]?\s*)", "", clean, flags=re.IGNORECASE).strip()
                clean = re.sub(r"[\*_`]", "", clean).strip()
                if 5 <= len(clean) <= 90:
                    fn_lower = filename.lower()
                    if ("lakshmikant" in fn_lower or "polit" in fn_lower) and "polit" not in clean.lower():
                        return f"{clean} (Polity)"
                    if "economy" in fn_lower and "economy" not in clean.lower():
                        return f"{clean} (Economy)"
                    if "history" in fn_lower and "history" not in clean.lower():
                        return f"{clean} (History)"
                    if "geography" in fn_lower and "geography" not in clean.lower():
                        return f"{clean} (Geography)"
                    return clean
    clean_fn = re.sub(r"\.[^/.]+$", "", filename)
    clean_fn = re.sub(r"[-_]+", " ", clean_fn)
    clean_fn = re.sub(r"[\(\)\[\]\{\}]", " ", clean_fn)
    clean_fn = re.sub(r"\b(19|20)\d{2}\b", "", clean_fn)
    clean_fn = re.sub(r"\b(book|notes|pdf|document|scanned|converted|download|untitled)\b", "", clean_fn, flags=re.IGNORECASE)
    clean_fn = re.sub(r"\bLakshmikant\b", "Laxmikanth", clean_fn, flags=re.IGNORECASE)
    clean_fn = re.sub(r"\bPolit\b", "Polity", clean_fn, flags=re.IGNORECASE)
    clean_fn = " ".join(clean_fn.split()).title()
    return clean_fn or "Study Note"


def chunk_text_by_boundary(text: str, target_size: int = 60_000) -> list[str]:
    """
    Splits text into chunks of approximately `target_size` characters,
    respecting semantic boundaries (paragraph breaks \n\n, newline \n, or sentence endings . )
    to prevent chopping words, definitions, or table cells across chunks.
    """
    if not text:
        return []
    if len(text) <= target_size:
        return [text]

    chunks = []
    start = 0
    total_len = len(text)

    while start < total_len:
        end = min(start + target_size, total_len)
        if end < total_len:
            # Look backwards from end for a good split point within the last 6000 chars (10% window)
            window_start = max(start + target_size - 6_000, start)
            window = text[window_start:end]

            # 1. Try paragraph break
            p_idx = window.rfind("\n\n")
            if p_idx != -1:
                split_point = window_start + p_idx + 2
            else:
                # 2. Try single newline
                n_idx = window.rfind("\n")
                if n_idx != -1:
                    split_point = window_start + n_idx + 1
                else:
                    # 3. Try sentence boundary (period followed by space or newline)
                    s_idx = max(window.rfind(". "), window.rfind(".\n"))
                    if s_idx != -1:
                        split_point = window_start + s_idx + 2
                    else:
                        # 4. Try whitespace
                        w_idx = window.rfind(" ")
                        if w_idx != -1:
                            split_point = window_start + w_idx + 1
                        else:
                            # Hard split if no delimiter found
                            split_point = end
        else:
            split_point = end

        chunk = text[start:split_point].strip()
        if chunk:
            chunks.append(chunk)
        start = split_point

    return chunks


@router.post("/pdf-split")
async def extract_pdf_split(pdf: UploadFile = File(...), job_id: Optional[str] = Form(None), allowed_subjects: Optional[str] = Form(None)):
    if not pdf.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="File must be a PDF")

    update_job_progress(job_id, 5, "Uploading and reading PDF...", state="Queued")
    buffer = await pdf.read()

    # 1. Check if the ENTIRE split result is already cached (instant skip!)
    cached_split = await get_pdf_cache(buffer, 'ai_split')
    if cached_split:
        print("[PDF-SPLIT CACHE HIT] Entire split response found!")
        update_job_progress(job_id, 100, "Loaded fully formatted notes from Server Cache instantly!", state="Completed", chunks=cached_split)
        asyncio.create_task(cleanup_job(job_id))
        return {"chunks": cached_split}

    update_job_progress(job_id, 10, "Extracting raw text from PDF...", state="Extracting")
    extracted_text = await get_pdf_cache(buffer, 'raw_text')
    
    if not extracted_text:
        try:
            extracted_text = await asyncio.to_thread(extract_raw_text, buffer)
            if not extracted_text or len(extracted_text.strip()) < 50:
                print("No readable embedded text found in PDF-split. Engaging OCR Fallback...")
                extracted_text = await asyncio.to_thread(extract_ocr_from_pdf_buffer, buffer, 20)
                
            if not extracted_text or len(extracted_text.strip()) < 50:
                update_job_progress(job_id, 0, "No readable text found in PDF.", state="Failed")
                raise HTTPException(status_code=400, detail="No readable text found. Ensure the PDF is not purely scanned images without OCR.")
            
            try:
                await set_pdf_cache(buffer, 'raw_text', extracted_text)
            except Exception as c_err:
                print(f"[RAW TEXT CACHE WRITE ERROR] {c_err}")
        except HTTPException:
            raise
        except Exception as e:
            update_job_progress(job_id, 0, f"Text extraction failed: {str(e)}", state="Failed")
            raise HTTPException(status_code=400, detail=f"PDF text extraction failed: {str(e)}")

    # Fully Dynamic Adaptive Chunking Algorithm (boundary-aware semantic splitting)
    total_len = len(extracted_text)
    CHUNK_SIZE = 60_000  # 60K chars per chunk
    text_chunks = chunk_text_by_boundary(extracted_text, CHUNK_SIZE)
    print(f"PDF size: {len(buffer)} bytes (~{total_len} chars) -> dynamically split into {len(text_chunks)} boundary-safe parallel chunks (0% text lost).")

    api_key = settings.GEMINI_API_KEY or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        return {
            "chunks": {
                "Economy": "Mock Economy data since API key is missing. " + extracted_text[:100],
                "History": "Mock History data since API key is missing."
            }
        }

    completed_chunks = 0
    total_chunks = len(text_chunks)

    # Bounded concurrency semaphore (max 10 parallel chunks) to prevent Gemini 429 rate limit
    sem = asyncio.Semaphore(10)

    async def process_chunk_with_progress(chunk, index, api_key, allowed_subjects_str):
        nonlocal completed_chunks
        async with sem:
            try:
                res = await process_chunk(chunk, index, api_key, allowed_subjects_str)
            except Exception as chunk_err:
                print(f"Chunk {index + 1} exception caught safely: {chunk_err}")
                res = {}
            completed_chunks += 1
            pct = 15 + int((completed_chunks / total_chunks) * 75)
            update_job_progress(job_id, pct, f"Processing subject categories... ({completed_chunks}/{total_chunks} sections done)", state="Formatting")
            print(f"  Split PDF Chunk {completed_chunks}/{total_chunks} done → {pct}%")
            return res

    print(f"Processing {total_chunks} chunks with bounded concurrency (5 max) and dynamic progress tracking...")
    tasks = [process_chunk_with_progress(chunk, i, api_key, allowed_subjects) for i, chunk in enumerate(text_chunks)]
    raw_results = await asyncio.gather(*tasks, return_exceptions=True)
    
    results = []
    for r in raw_results:
        if isinstance(r, Exception):
            print(f"Gather returned exception: {r}")
        elif isinstance(r, dict):
            results.append(r)

    # Matrix Merging
    raw_merged = {}
    for chunk_obj in results:
        if not chunk_obj:
            continue
        for subject, content in chunk_obj.items():
            if isinstance(content, str) and len(content.strip()) > 10:
                if subject not in raw_merged:
                    raw_merged[subject] = content
                else:
                    raw_merged[subject] += "\n\n" + content

    # Consolidation: Prevent 1-2 line thin fragment notes (< 500 chars)
    merged_chunks = {}
    if raw_merged:
        dominant_subject = max(raw_merged.keys(), key=lambda k: len(raw_merged[k]))
        for subject, content in raw_merged.items():
            formatted_content = format_json_val_to_markdown(content).strip()
            if len(formatted_content) >= 500 or subject == dominant_subject:
                merged_chunks[subject] = formatted_content
            else:
                # Merge thin snippet into dominant primary subject note under a clear section
                if dominant_subject not in merged_chunks:
                    merged_chunks[dominant_subject] = format_json_val_to_markdown(raw_merged[dominant_subject]).strip()
                merged_chunks[dominant_subject] += f"\n\n### Related Observations ({subject})\n" + formatted_content

    if not merged_chunks:
        if extracted_text and len(extracted_text.strip()) > 50:
            print("PDF Split produced empty subject dict; placing document text into General Studies fallback.")
            merged_chunks = {"General Studies": extracted_text[:100_000]}
        else:
            update_job_progress(job_id, 0, "AI could not extract subject categories from this document.", state="Failed")
            raise HTTPException(status_code=400, detail="AI failed to extract any relevant subject categories from the document.")

    update_job_progress(job_id, 100, "Extraction complete!", state="Completed", chunks=merged_chunks)
    asyncio.create_task(cleanup_job(job_id))
    try:
        await set_pdf_cache(buffer, 'ai_split', merged_chunks)
    except Exception as cache_err:
        print(f"[PDF-SPLIT CACHE WRITE ERROR] {cache_err}")
    return {"chunks": merged_chunks}


async def process_single_pdf_chunk(chunk_text: str, index: int, api_key: str):
    prompt = get_pdf_general_extraction_prompt(chunk_text, index)
    prompt += """

CRITICAL HEADING AND CONTENT BALANCE INSTRUCTIONS:
1. DO NOT OVER-HEADER THE DOCUMENT: Do NOT create a new header (## or ###) every 1-2 sentences. Avoid turning every numbered point (like 1.1, 1.2, 1.3) into a separate massive heading.
2. CONTINUOUS EXHAUSTIVE PROSE: Group related concepts together into rich, comprehensive, textbook-style explanatory paragraphs under broad thematic sections.
3. USE INLINE HIGHLIGHTS: For sub-topics, landmark cases, and indicators, use bold inline lead-ins inside paragraphs rather than creating dozens of fragmented headers.
4. TEXT-TO-HEADER RATIO: The notes MUST be 80%+ rich, substantive explanatory paragraphs and text, NOT a thin skeleton of headers."""

    try:
        client = genai.Client(api_key=api_key)
        response = await asyncio.wait_for(
            client.aio.models.generate_content(
                model='gemini-2.5-flash',
                contents=prompt,
                config=genai_types.GenerateContentConfig(
                    max_output_tokens=16384,
                )
            ),
            timeout=60.0
        )
        return response.text.strip() if response.text else ""
    except Exception as e:
        print(f"Single PDF Chunk {index + 1} primary processing failed ({type(e).__name__}: {e}). Initiating OpenRouter Fallback...")
        openrouter_key = os.environ.get("OPENROUTER_API_KEY")
        if openrouter_key:
            try:
                async with httpx.AsyncClient() as http_client:
                    resp = await http_client.post(
                        "https://openrouter.ai/api/v1/chat/completions",
                        headers={"Authorization": f"Bearer {openrouter_key}"},
                        json={
                            "model": "openai/gpt-4o-mini",
                            "messages": [
                                {"role": "user", "content": prompt}
                            ]
                        },
                        timeout=60.0
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                        if content and len(content.strip()) > 10:
                            print(f"OpenRouter Fallback Succeeded for Single PDF Chunk {index + 1}")
                            return content.strip()
            except Exception as or_err:
                print(f"OpenRouter Fallback Failed for Single PDF Chunk {index + 1}: {or_err}")
        return ""


@router.post("/pdf")
async def extract_pdf_general(pdf: UploadFile = File(...), job_id: Optional[str] = Form(None), note_id: Optional[str] = Form(None)):
    if not pdf.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="File must be a PDF")
        
    # Idempotency Check
    if note_id and db:
        try:
            doc_snap = await asyncio.to_thread(lambda: db.collection("cloud_notes").document(note_id).get())
            if doc_snap.exists:
                data = doc_snap.to_dict()
                if data.get("isExtracting") is False and data.get("content") and "AI is analyzing" not in data.get("content"):
                    print(f"Note {note_id} already extracted, skipping duplicate processing.")
                    return {"text": data.get("content")}
        except Exception as e:
            print(f"[Idempotency Check Error] {e}")
            
    update_job_progress(job_id, 10, "Initializing and caching document...", state="Queued")
    buffer = await pdf.read()
    
    # 1. Check if ENTIRE formatted notes are already cached (instant skip)
    cached_ai = await get_pdf_cache(buffer, 'ai_general')
    if cached_ai:
        print("[PDF CACHE HIT] Entire AI-formatted notes found!")
        ai_title = derive_ai_note_title(pdf.filename, cached_ai)
        update_job_progress(job_id, 100, "Loaded formatted notes from Server Cache instantly!", state="Completed", extracted_text=cached_ai, extracted_title=ai_title)
        complete_note_extraction(note_id, cached_ai, title=ai_title)
        asyncio.create_task(cleanup_job(job_id))
        return {"text": cached_ai, "title": ai_title}

    doc_id = job_id or str(uuid.uuid4())
    storage_path = f"uploads/pdfs/{doc_id}.pdf"
    
    # 1. Upload to Firebase Storage
    if bucket:
        try:
            def _upload():
                blob = bucket.blob(storage_path)
                blob.upload_from_string(buffer, content_type="application/pdf")
            await asyncio.to_thread(_upload)
        except Exception as e:
            print(f"[Storage Warning] Could not upload to Firebase Storage: {e}")
            
    # 2. Create Firestore Metadata
    doc_ref = None
    if db:
        try:
            def _create_doc():
                doc_ref = db.collection("documents").document(doc_id)
                doc_ref.set({
                    "documentId": doc_id,
                    "filename": pdf.filename,
                    "storagePath": storage_path,
                    "status": "extracting",
                    "createdAt": datetime.utcnow()
                })
            await asyncio.to_thread(_create_doc)
        except Exception as e:
            print(f"[Firestore Warning] Could not create metadata: {e}")

    update_job_progress(job_id, 30, "Extracting raw text using OCR pipeline...", state="Extracting")
    try:
        extracted_text = await asyncio.to_thread(extract_raw_text, buffer)
        if not extracted_text or len(extracted_text.strip()) < 50:
            print("No readable embedded text found in PDF. Engaging OCR Fallback...")
            extracted_text = await asyncio.to_thread(extract_ocr_from_pdf_buffer, buffer, 20)
            
        if not extracted_text or len(extracted_text.strip()) < 50:
            raise HTTPException(status_code=400, detail="No readable text found. Ensure the PDF is not purely scanned images without OCR.")
    except Exception as e:
        update_job_progress(job_id, 0, f"Failed: {str(e)}", state="Failed")
        complete_note_extraction(note_id, f"Extraction Failed: {str(e)}")
        asyncio.create_task(cleanup_job(job_id))
        if bucket:
            try:
                await asyncio.to_thread(lambda: bucket.blob(storage_path).delete())
            except Exception as del_err:
                print(f"[Storage Cleanup Error] {del_err}")
        raise HTTPException(status_code=500, detail=f"PDF extraction failed: {str(e)}")

    api_key = settings.GEMINI_API_KEY or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        return {
            "text": "Mock Extraction text since Google API Key is missing.\n\n" + extracted_text[:500]
        }

    # Fully Dynamic Adaptive Chunking Algorithm (boundary-aware semantic splitting)
    total_len = len(extracted_text)
    CHUNK_SIZE = 60_000  # 60K chars per chunk
    text_chunks = chunk_text_by_boundary(extracted_text, CHUNK_SIZE)
    print(f"Single PDF size: {len(buffer)} bytes (~{total_len} chars) -> dynamically split into {len(text_chunks)} boundary-safe parallel chunks (0% text lost).")

    update_job_progress(job_id, 60, "AI is structuring notes in parallel...", state="Formatting")

    completed_chunks = 0
    total_chunks = len(text_chunks)
    sem = asyncio.Semaphore(10)

    async def _process_with_progress(chunk, index, key):
        nonlocal completed_chunks
        async with sem:
            res = await process_single_pdf_chunk(chunk, index, key)
            completed_chunks += 1
            pct = 60 + int((completed_chunks / total_chunks) * 35)
            update_job_progress(job_id, pct, f"Formatting notes... ({completed_chunks}/{total_chunks} sections done)", state="Formatting")
            return res

    print(f"Processing {total_chunks} chunks with bounded concurrency (10 max) for Single PDF...")
    tasks = [_process_with_progress(chunk, i, api_key) for i, chunk in enumerate(text_chunks)]
    results = await asyncio.gather(*tasks)

    valid_results = [r for r in results if r]
    if not valid_results:
        if extracted_text and len(extracted_text.strip()) > 50:
            print("[Single PDF Fallback] Primary & OpenRouter AI failed; using cleaned raw extracted text.")
            response_text = f"# {pdf.filename}\n\n" + extracted_text
        else:
            update_job_progress(job_id, 0, "AI generation failed for all sections.", state="Failed")
            complete_note_extraction(note_id, "Extraction Failed: AI could not generate notes.")
            asyncio.create_task(cleanup_job(job_id))
            if bucket:
                try:
                    await asyncio.to_thread(lambda: bucket.blob(storage_path).delete())
                except Exception as del_err:
                    print(f"[Storage Cleanup Error] {del_err}")
            raise HTTPException(status_code=500, detail="AI generation failed for all sections. The document may be empty or corrupted.")
    else:
        formatted_results = [format_json_val_to_markdown(r).strip() for r in valid_results if r]
        response_text = "\n\n---\n\n".join([r for r in formatted_results if len(r) > 10])

    ai_generated_title = derive_ai_note_title(pdf.filename, response_text)
    update_job_progress(job_id, 100, "Extraction complete!", state="Completed", extracted_text=response_text, extracted_title=ai_generated_title)
    complete_note_extraction(note_id, response_text, title=ai_generated_title)
    await set_pdf_cache(buffer, 'ai_general', response_text)
    asyncio.create_task(cleanup_job(job_id))
    return {
        "text": response_text,
        "title": ai_generated_title
    }



@router.post("/docx")
async def extract_docx_general(document: UploadFile = File(...), job_id: Optional[str] = Form(None), note_id: Optional[str] = Form(None)):
    if not (document.filename.lower().endswith(".docx") or document.filename.lower().endswith(".doc")):
        raise HTTPException(status_code=400, detail="File must be a Word Document (.doc or .docx)")
        
    # Idempotency Check
    if note_id and db:
        try:
            doc_snap = await asyncio.to_thread(lambda: db.collection("cloud_notes").document(note_id).get())
            if doc_snap.exists:
                data = doc_snap.to_dict()
                if data.get("isExtracting") is False and data.get("content") and "AI is analyzing" not in data.get("content"):
                    print(f"Note {note_id} already extracted, skipping duplicate processing.")
                    return {"text": data.get("content")}
        except Exception as e:
            print(f"[Idempotency Check Error] {e}")
            
    update_job_progress(job_id, 10, "Initializing and caching document...", state="Queued")
    buffer = await document.read()
    
    # 1. Check if ENTIRE formatted notes are already cached (instant skip)
    cached_ai = await get_pdf_cache(buffer, 'ai_general')
    if cached_ai:
        print("[DOCX CACHE HIT] Entire AI-formatted notes found!")
        ai_title = derive_ai_note_title(document.filename, cached_ai)
        update_job_progress(job_id, 100, "Loaded formatted notes from Server Cache instantly!", state="Completed", extracted_text=cached_ai, extracted_title=ai_title)
        complete_note_extraction(note_id, cached_ai, title=ai_title)
        asyncio.create_task(cleanup_job(job_id))
        return {"text": cached_ai, "title": ai_title}

    doc_id = job_id or str(uuid.uuid4())
    storage_path = f"uploads/docx/{doc_id}.docx"
    
    # 1. Upload to Firebase Storage
    if bucket:
        try:
            def _upload():
                blob = bucket.blob(storage_path)
                blob.upload_from_string(buffer, content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
            await asyncio.to_thread(_upload)
        except Exception as e:
            print(f"[Storage Warning] Could not upload to Firebase Storage: {e}")
            
    # 2. Create Firestore Metadata
    doc_ref = None
    if db:
        try:
            def _create_doc():
                doc_ref = db.collection("documents").document(doc_id)
                doc_ref.set({
                    "documentId": doc_id,
                    "filename": document.filename,
                    "storagePath": storage_path,
                    "status": "extracting",
                    "createdAt": datetime.utcnow()
                })
            await asyncio.to_thread(_create_doc)
        except Exception as e:
            print(f"[Firestore Warning] Could not create metadata: {e}")

    update_job_progress(job_id, 30, "Extracting raw text using Mammoth...", state="Extracting")
    try:
        extracted_text = await asyncio.to_thread(extract_raw_docx_text, buffer)
        if not extracted_text or len(extracted_text.strip()) < 50:
            raise HTTPException(status_code=400, detail="No readable text found. Ensure the Word document contains text.")
    except Exception as e:
        update_job_progress(job_id, 0, f"Failed: {str(e)}", state="Failed")
        complete_note_extraction(note_id, f"Extraction Failed: {str(e)}")
        asyncio.create_task(cleanup_job(job_id))
        if bucket:
            try:
                await asyncio.to_thread(lambda: bucket.blob(storage_path).delete())
            except Exception as del_err:
                print(f"[Storage Cleanup Error] {del_err}")
        raise HTTPException(status_code=500, detail=f"DOCX extraction failed: {str(e)}")

    api_key = settings.GEMINI_API_KEY or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        return {
            "text": "Mock Extraction text since Google API Key is missing.\n\n" + extracted_text[:500]
        }

    # Fully Dynamic Adaptive Chunking for DOCX (handles 2MB to 100MB files with 0% text loss)
    CHUNK_SIZE = 60_000  # 60K chars per chunk
    num_chunks = max(1, math.ceil(len(extracted_text) / CHUNK_SIZE))
    text_chunks = [extracted_text[i * CHUNK_SIZE : (i + 1) * CHUNK_SIZE] for i in range(num_chunks)]
    print(f"DOCX size: {len(buffer)} bytes (~{len(extracted_text)} chars) -> dynamically split into {len(text_chunks)} parallel chunks (0% text lost).")

    update_job_progress(job_id, 60, "AI is structuring notes in parallel...", state="Formatting")

    completed_chunks = 0
    total_chunks = len(text_chunks)

    async def _process_with_progress(chunk, index, key):
        nonlocal completed_chunks
        res = await process_single_pdf_chunk(chunk, index, key)
        completed_chunks += 1
        pct = 60 + int((completed_chunks / total_chunks) * 35)
        update_job_progress(job_id, pct, f"Formatting notes... ({completed_chunks}/{total_chunks} sections done)", state="Formatting")
        return res

    print(f"Processing {total_chunks} chunks in parallel for DOCX...")
    tasks = [_process_with_progress(chunk, i, api_key) for i, chunk in enumerate(text_chunks)]
    results = await asyncio.gather(*tasks)

    valid_results = [r for r in results if r]
    if not valid_results:
        if extracted_text and len(extracted_text.strip()) > 50:
            print("[DOCX Fallback] Primary & OpenRouter AI failed; using cleaned raw extracted text.")
            response_text = f"# {document.filename}\n\n" + extracted_text
        else:
            update_job_progress(job_id, 0, "AI generation failed for all sections.", state="Failed")
            complete_note_extraction(note_id, "Extraction Failed: AI could not generate notes.")
            asyncio.create_task(cleanup_job(job_id))
            if bucket:
                try:
                    await asyncio.to_thread(lambda: bucket.blob(storage_path).delete())
                except Exception as del_err:
                    print(f"[Storage Cleanup Error] {del_err}")
            raise HTTPException(status_code=500, detail="AI generation failed for all sections. The document may be empty or corrupted.")
    else:
        formatted_results = [format_json_val_to_markdown(r).strip() for r in valid_results if r]
        response_text = "\n\n---\n\n".join([r for r in formatted_results if len(r) > 10])

    ai_generated_title = derive_ai_note_title(document.filename, response_text)
    update_job_progress(job_id, 100, "Extraction complete!", state="Completed", extracted_text=response_text, extracted_title=ai_generated_title)
    complete_note_extraction(note_id, response_text, title=ai_generated_title)
    await set_pdf_cache(buffer, 'ai_general', response_text)
    asyncio.create_task(cleanup_job(job_id))
    return {
        "text": response_text,
        "title": ai_generated_title
    }


@router.post("/ocr")
async def extract_ocr(req: OCRRequest):
    if not req.base64Image:
        raise HTTPException(status_code=400, detail="Missing base64Image")
        
    base64_data = req.base64Image
    if "," in base64_data:
        base64_data = base64_data.split(",")[1]
        
    try:
        image_bytes = base64.b64decode(base64_data)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid base64 string")

    api_key = settings.GEMINI_API_KEY or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")

    prompt = HANDWRITTEN_NOTES_EXTRACTION_PROMPT

    extracted_text = ""

    # Primary: Google Gemini Vision
    if api_key:
        try:
            client = genai.Client(api_key=api_key)
            response = await client.aio.models.generate_content(
                model="gemini-2.5-flash",
                contents=[
                    prompt,
                    genai_types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg")
                ]
            )
            extracted_text = response.text.strip() if response.text else ""
        except Exception as e:
            print(f"[OCR Gemini Primary Error] {e}. Initiating OpenRouter Vision Fallback...")

    # Fallback: OpenRouter Vision (openai/gpt-4o-mini)
    if not extracted_text:
        openrouter_key = os.environ.get("OPENROUTER_API_KEY")
        if openrouter_key:
            try:
                async with httpx.AsyncClient() as http_client:
                    resp = await http_client.post(
                        "https://openrouter.ai/api/v1/chat/completions",
                        headers={"Authorization": f"Bearer {openrouter_key}"},
                        json={
                            "model": "openai/gpt-4o-mini",
                            "messages": [
                                {
                                    "role": "user",
                                    "content": [
                                        {"type": "text", "text": prompt},
                                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64_data}"}}
                                    ]
                                }
                            ]
                        },
                        timeout=60.0
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                        if content and len(content.strip()) > 10:
                            extracted_text = content.strip()
                            print("[OCR OpenRouter Vision Fallback SUCCESS]")
            except Exception as or_err:
                print(f"[OCR OpenRouter Vision Fallback Error] {or_err}")

    # Pillar 5 Fallback: RapidOCR local engine if cloud AI vision is unavailable or rate-limited
    if not extracted_text:
        try:
            print("[OCR Fallback] Engaging Zero-Cost Local RapidOCR Engine for image bytes...")
            from rapidocr_onnxruntime import RapidOCR
            global _ocr_engine_instance
            if _ocr_engine_instance is None:
                _ocr_engine_instance = RapidOCR()
            result, _ = _ocr_engine_instance(image_bytes)
            if result:
                lines = [line[1] for line in result if line and len(line) > 1]
                extracted_text = "\n".join(lines).strip()
                if extracted_text:
                    print(f"[OCR RapidOCR Fallback SUCCESS] Extracted {len(lines)} lines of text.")
        except Exception as local_ocr_err:
            print(f"[OCR RapidOCR Fallback Error] {local_ocr_err}")

    if not extracted_text:
        update_job_progress(req.jobId, 0, "Failed: Could not read image text.", state="Failed")
        complete_note_extraction(req.noteId, "OCR Failed: AI could not read image notes.")
        raise HTTPException(status_code=500, detail="Failed to read handwritten/image notes. Ensure the image is clear and readable.")

    update_job_progress(req.jobId, 100, "OCR Extraction complete!", state="Completed", extracted_text=extracted_text)
    complete_note_extraction(req.noteId, extracted_text)
    return {"text": extracted_text}


RAW_UPSC_SCHEMA_DICT = {
    'type': 'object',
    'properties': {
        'results': {
            'type': 'array',
            'minItems': 9,
            'maxItems': 12,
            'items': {
                'type': 'object',
                'properties': {
                    'title': {'type': 'string', 'description': 'The exact UPSC Syllabus topic name.'},
                    'tags': {'type': 'array', 'items': {'type': 'string'}, 'description': 'Syllabus tags e.g. ["GS2", "Polity"]'},
                    'content': {'type': 'string', 'description': 'An exhaustive 600-700+ word multi-section UPSC Mains & Prelims editorial analysis formatted in clean Markdown.'}
                },
                'required': ['title', 'tags', 'content']
            }
        }
    },
    'required': ['results']
}

_ocr_engine_instance = None

def extract_ocr_from_pdf_buffer(buffer: bytes, max_pages: int = 6) -> str:
    """Pillar 5: Zero-Cost Local OCR Fallback using PyMuPDF rendering & RapidOCR (PaddleOCR port)."""
    global _ocr_engine_instance
    import gc
    doc = fitz.open(stream=buffer, filetype="pdf")
    ocr_text = ""
    try:
        if _ocr_engine_instance is None:
            from rapidocr_onnxruntime import RapidOCR
            _ocr_engine_instance = RapidOCR()
            
        pages_to_process = min(len(doc), max_pages)
        for page_num in range(pages_to_process):
            page = doc[page_num]
            pix = page.get_pixmap(dpi=100)
            img_bytes = pix.tobytes("jpg")
            result, _ = _ocr_engine_instance(img_bytes)
            if result:
                for line in result:
                    ocr_text += line[1] + "\n"
            gc.collect()
    except Exception as e:
        print(f"[Local OCR Fallback Warning] {e}")
    finally:
        doc.close()
    return ocr_text

@router.post("/newspaper")
async def process_newspaper(req: NewspaperRequest):
    import httpx
    import re
    
    # 1. Download PDF natively bypassing Next.js constraints
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(req.fileUrl, timeout=60.0)
            resp.raise_for_status()
            buffer = resp.content
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to download PDF: {str(e)}")

    # 2. Extract Text using PyMuPDF (fitz)
    try:
        extracted_text = await asyncio.to_thread(extract_raw_text, buffer)
        # Pillar 5: Zero-cost local OCR fallback for scanned PDFs
        if not extracted_text or len(extracted_text.strip()) < 50:
            print("[Pillar 5] No readable embedded text found in PDF. Engaging Zero-Cost Local RapidOCR Fallback...")
            extracted_text = await asyncio.to_thread(extract_ocr_from_pdf_buffer, buffer, 6)
            
        if not extracted_text or len(extracted_text.strip()) < 50:
            raise HTTPException(status_code=400, detail="No readable text found in PDF even after OCR fallback.")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF extraction failed: {str(e)}")

    # 3. Pillar 1 & 2: Local Regex Noise Cleaner & UPSC Keyword Scorer
    cleaned_text = clean_newspaper_text(extracted_text)
    filtered_text = score_and_filter_upsc_content(cleaned_text, target_max_chars=120000)

    api_key = settings.GEMINI_API_KEY or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    openrouter_key = getattr(settings, "OPENROUTER_API_KEY", None) or os.environ.get("OPENROUTER_API_KEY")
    
    if not api_key and not openrouter_key:
        raise HTTPException(status_code=500, detail="Both Google API and OpenRouter API keys are missing.")

    client = genai.Client(api_key=api_key) if api_key else None

    # 4. Pillar 4: Bypassed Stage 1 screening to prevent input text starvation
    synthesis_payload = filtered_text

    # 5. Pillar 3 & Stage 2: Deep Synthesis with Native responseSchema
    prompt = get_current_affairs_prompt(req.provider)

    result_text = ""
    parsed_results = []
    
    try:
        if not api_key:
            raise ValueError("Google API Key missing, jumping to OpenRouter fallback.")
            
        response = await asyncio.wait_for(
            client.aio.models.generate_content(
                model='gemini-2.5-flash',
                contents=f"{prompt}\n\nTEXT:\n{synthesis_payload}",
                config=genai_types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=RAW_UPSC_SCHEMA_DICT,
                    max_output_tokens=65536
                )
            ),
            timeout=540.0
        )
        result_text = response.text.strip() if response.text else ""
        if result_text:
            if result_text.startswith("```"):
                result_text = re.sub(r'^```(?:json)?\s*', '', result_text, flags=re.IGNORECASE)
                result_text = re.sub(r'\s*```$', '', result_text).strip()
            try:
                parsed = json.loads(result_text)
            except Exception as json_err:
                print(f"[JSON Parse Warning] Direct JSON decode failed: {json_err}. Repairing via json_repair...")
                import json_repair
                parsed = json_repair.loads(result_text)

            if isinstance(parsed, dict) and "results" in parsed:
                parsed_results = parsed["results"]
            elif isinstance(parsed, list):
                parsed_results = parsed

            if not isinstance(parsed_results, list) or len(parsed_results) == 0:
                raise ValueError("Gemini returned empty or invalid results array.")
    except Exception as gError:
        print(f"Gemini Processing Failed: {gError}. Initiating OpenRouter Fallback...")
        if not openrouter_key:
            raise HTTPException(status_code=500, detail=f"Gemini Validation Crash: {gError}. No OpenRouter fallback available.")
            
        or_prompt = f"""You are a top-tier UPSC Civil Services Examiner analyzing today's {req.provider}. 
Extract EXACTLY 9 distinct, high-yield UPSC topics from this pre-filtered text. Do not return any fewer than 9 articles.

CRITICAL MANDATORY LENGTH & DEPTH REQUIREMENTS:
For EVERY extracted topic/block, write an EXHAUSTIVE, IN-DEPTH UPSC MASTER MENTOR ANALYSIS of ~600 TO 800 WORDS.

FORMATTING RULE: You MUST use proper Markdown spacing for readability! Use `\n\n` to create new paragraphs, and `##` or `###` for subheadings. Do NOT output a single wall of text!

You MUST include ALL 5 of the following structured sections with sub-headings and detailed bullet points in the 'content' string for EVERY topic:

### Context & Deep Background (150-200 words)
### Key Technical Highlights & Data Points (200-250 words)
### Constitutional, Legal & Policy Framework (150-200 words)
### Comparative & Analytical Breakdown (100-150 words)
### UPSC Exam Relevance & Key Takeaways (100-150 words)

Write with maximum analytical detail, depth, and academic rigor."""

        try:
            async with httpx.AsyncClient() as client_or:
                or_resp = await client_or.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={"Authorization": f"Bearer {openrouter_key}"},
                    json={
                        "model": "openai/gpt-4o-mini",
                        "response_format": { "type": "json_schema", "json_schema": { "name": "upsc_articles", "schema": RAW_UPSC_SCHEMA_DICT } },
                        "max_tokens": 16384,
                        "messages": [
                            {"role": "system", "content": "You are a top-tier UPSC Civil Services Examiner. Return a JSON object with a 'results' array."},
                            {"role": "user", "content": f"{or_prompt}\n\nTEXT:\n{synthesis_payload}"}
                        ]
                    },
                    timeout=540.0
                )
                or_resp.raise_for_status()
                or_data = or_resp.json()
                result_text = or_data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
                if result_text:
                    if result_text.startswith("```"):
                        result_text = re.sub(r'^```(?:json)?\s*', '', result_text, flags=re.IGNORECASE)
                        result_text = re.sub(r'\s*```$', '', result_text).strip()
                    try:
                        parsed = json.loads(result_text)
                    except Exception as json_err:
                        print(f"[OpenRouter JSON Parse Warning] {json_err}. Repairing via json_repair...")
                        if _HAS_JSON_REPAIR:
                            parsed = _json_repair.loads(result_text)
                        else:
                            raise json_err

                    if isinstance(parsed, dict) and "results" in parsed:
                        parsed_results = parsed["results"]
                    elif isinstance(parsed, list):
                        parsed_results = parsed
        except Exception as orError:
            raise HTTPException(status_code=500, detail=f"Both primary Gemini and OpenRouter fallback failed: {orError}")

    if not parsed_results:
        raise HTTPException(status_code=500, detail="The AI successfully read the document but output 0 items!")

    return {"results": parsed_results}


# --- CLOUD VAULT PDF SUBJECT SEGREGATION ENGINE ---

CORE_SUBJECTS = ["Geography", "History", "Art & Culture", "Economy", "Environment", "Polity", "Science and Technology"]
OPTIONAL_SUBJECTS = ["Geography", "History", "Public Administration", "Political Science & IR", "Sociology", "Psychology", "Philosophy", "Economics", "Anthropology"]
OTHER_SUBJECTS = ["Physics", "Chemistry", "Mathematics", "Statistics", "Botany", "Zoology", "Geology", "Agriculture", "Animal Husbandry", "Civil Engineering", "Electrical Engineering", "Mechanical Engineering"]
ALL_ALLOWED_SUBJECTS = CORE_SUBJECTS + OPTIONAL_SUBJECTS + OTHER_SUBJECTS

SEGREGATE_NOTES_SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "subject": {"type": "string"},
            "categoryType": {"type": "string"},
            "title": {"type": "string"},
            "content": {"type": "string"},
            "tags": {
                "type": "array",
                "items": {"type": "string"}
            }
        },
        "required": ["subject", "categoryType", "title", "content", "tags"]
    }
}

def sanitize_and_validate_segregated_notes(notes: list, pdf_title: str) -> list:
    if not isinstance(notes, list) or len(notes) == 0:
        return [{
            "subject": "Polity",
            "categoryType": "core",
            "title": f"{pdf_title} - General Notes",
            "content": f"# {pdf_title}\n\nAutomated extraction did not find distinct subject divisions. Notes saved under Polity.",
            "tags": ["polity", "general"]
        }]

    validated = []
    for item in notes:
        if not isinstance(item, dict):
            continue
        raw_subj = str(item.get("subject", "")).strip()
        matched_subj = "Polity"
        for s in ALL_ALLOWED_SUBJECTS:
            if s.lower() == raw_subj.lower():
                matched_subj = s
                break
        else:
            for s in CORE_SUBJECTS:
                if s.lower() in raw_subj.lower():
                    matched_subj = s
                    break

        cat_type = "core"
        if matched_subj in CORE_SUBJECTS:
            cat_type = "core"
        elif matched_subj in OPTIONAL_SUBJECTS:
            cat_type = "optional"
        elif matched_subj in OTHER_SUBJECTS:
            cat_type = "other"

        clean_title = str(item.get("title", "")).strip()
        if len(clean_title) < 5:
            clean_title = f"{pdf_title} - {matched_subj}"

        tags = item.get("tags")
        clean_tags = []
        if isinstance(tags, list):
            clean_tags = [re.sub(r'^#', '', str(t)).lower().strip() for t in tags if str(t).strip()]
        if not clean_tags:
            clean_tags = [matched_subj.lower().replace(" ", "")]

        content = str(item.get("content", "")).strip() or f"# {clean_title}\n\nNo content extracted."

        validated.append({
            "subject": matched_subj,
            "categoryType": cat_type,
            "title": clean_title,
            "content": content,
            "tags": clean_tags
        })

    return validated or [{
        "subject": "Polity",
        "categoryType": "core",
        "title": f"{pdf_title} - General Notes",
        "content": f"# {pdf_title}\n\nAutomated extraction did not find distinct subject divisions. Notes saved under Polity.",
        "tags": ["polity", "general"]
    }]


async def run_subject_segregation(truncated_text: str, pdf_title: str) -> list:
    api_key = settings.GEMINI_API_KEY or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    openrouter_key = os.environ.get("OPENROUTER_API_KEY")

    allowed_core_str = ", ".join(CORE_SUBJECTS)
    allowed_opt_str = ", ".join(OPTIONAL_SUBJECTS)

    system_instruction = get_pdf_segregation_prompt(allowed_core_str, allowed_opt_str)

    prompt = f"{system_instruction}\n\nDOCUMENT TITLE: {pdf_title}\n\nDOCUMENT TEXT:\n{truncated_text}"

    parsed_notes = None

    if api_key:
        try:
            client = genai.Client(api_key=api_key)
            response = await asyncio.wait_for(
                client.aio.models.generate_content(
                    model='gemini-2.5-flash',
                    contents=prompt,
                    config=genai_types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=SEGREGATE_NOTES_SCHEMA
                    )
                ),
                timeout=90.0
            )
            if response.text:
                raw = response.text.strip()
                if raw.startswith("```"):
                    raw = re.sub(r'^```(?:json)?\s*', '', raw, flags=re.IGNORECASE)
                    raw = re.sub(r'\s*```$', '', raw).strip()
                parsed_notes = json.loads(raw)
        except Exception as e:
            print(f"[Segregate API] Gemini 2.5 Flash failed: {e}. Trying OpenRouter fallback...")

    if not parsed_notes and openrouter_key:
        try:
            async with httpx.AsyncClient() as client_or:
                res = await client_or.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={"Authorization": f"Bearer {openrouter_key}"},
                    json={
                        "model": "openai/gpt-4o-mini",
                        "messages": [{"role": "user", "content": prompt}],
                        "response_format": {"type": "json_object"},
                        "temperature": 0.2
                    },
                    timeout=90.0
                )
                res.raise_for_status()
                data = res.json()
                raw_content = data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
                if raw_content:
                    if raw_content.startswith("```"):
                        raw_content = re.sub(r'^```(?:json)?\s*', '', raw_content, flags=re.IGNORECASE)
                        raw_content = re.sub(r'\s*```$', '', raw_content).strip()
                    parsed = json.loads(raw_content)
                    if isinstance(parsed, list):
                        parsed_notes = parsed
                    elif isinstance(parsed, dict):
                        parsed_notes = parsed.get("notes") or parsed.get("data") or parsed.get("results")
        except Exception as e:
            print(f"[Segregate API] OpenRouter fallback failed: {e}")

    return sanitize_and_validate_segregated_notes(parsed_notes or [], pdf_title)


from fastapi import Request

@router.post("/segregate-pdf")
async def segregate_pdf(
    request: Request,
    pdf: Optional[UploadFile] = File(None),
    fileUrl: Optional[str] = Form(None),
    pdfTitle: Optional[str] = Form(None)
):
    buffer = None
    title = pdfTitle or "Document"
    url = fileUrl

    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        try:
            body = await request.json()
            url = body.get("fileUrl") or url
            title = body.get("pdfTitle") or body.get("title") or title
        except Exception as e:
            print(f"[Segregate API] JSON body parse error: {e}")
    elif pdf is not None:
        buffer = await pdf.read()
        title = pdfTitle or pdf.filename or "Document"

    if not buffer and url:
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.get(url, timeout=60.0)
                resp.raise_for_status()
                buffer = resp.content
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Failed to download PDF from URL: {e}")

    if not buffer:
        raise HTTPException(status_code=400, detail="Missing PDF file or fileUrl")

    # 1. Extract text using PyMuPDF
    extracted_text = extract_raw_text(buffer)
    if not extracted_text or len(extracted_text.strip()) < 50:
        # Fallback to local OCR if scanned/image PDF
        try:
            extracted_text = extract_ocr_text_from_pdf(buffer)
        except Exception as ocr_err:
            print(f"[Segregate API] OCR fallback failed: {ocr_err}")

    if not extracted_text or len(extracted_text.strip()) < 50:
        raise HTTPException(status_code=400, detail="No readable text found in PDF. Ensure the file contains text or clear images.")

    # 2. Clean and truncate text
    cleaned_text = clean_newspaper_text(extracted_text)
    truncated_text = cleaned_text[:35000] if len(cleaned_text) > 35000 else cleaned_text

    # 3. Segregate text into UPSC subject notes
    notes = await run_subject_segregation(truncated_text, title)

    return {
        "success": True,
        "notes": notes,
        "textLength": len(extracted_text)
    }

