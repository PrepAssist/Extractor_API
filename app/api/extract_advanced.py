from fastapi import APIRouter, UploadFile, File, HTTPException, Form
from typing import Optional
import asyncio
import hashlib
import json
import os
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


def extract_raw_docx_text(buffer: bytes) -> str:
    docx_file = io.BytesIO(buffer)
    result = mammoth.extract_raw_text(docx_file)
    return result.value

router = APIRouter(prefix="/extract/advanced", tags=["Advanced Extraction"])

def update_job_progress(job_id: Optional[str], progress: int, status: str, state: str = "Extracting", extracted_text: Optional[str] = None):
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
            
        db.collection("extraction_jobs").document(job_id).set(update_data, merge=True)
    except Exception as e:
        print(f"[Progress Update Failed] {e}")

async def cleanup_job(job_id: Optional[str]):
    """Background task to delete the extraction_job document after a delay."""
    if not job_id or not db:
        return
    try:
        await asyncio.sleep(60) # Give UI time to read 100% complete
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
    text = ""
    for page in doc:
        text += page.get_text("text")
    doc.close()
    return text

async def get_pdf_cache(buffer: bytes, cache_type: str):
    # Caching disabled by tech lead order
    return None

async def set_pdf_cache(buffer: bytes, cache_type: str, payload: dict | str):
    # Caching disabled by tech lead order
    pass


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
    prompt = f"""You are an expert UPSC instructor. Classify this PDF extract into UPSC subjects.

ALLOWED SUBJECTS (use EXACT keys): {allowed_list}

RULES:
1. Output ONLY a raw JSON object — no markdown fences, no backticks, no explanation.
2. Keys MUST be from the allowed subjects list above. IF A TOPIC IS NOT IN THE ALLOWED SUBJECTS LIST, DO NOT CREATE IT. MAPPING IT TO THE CLOSEST EXISTING SUBJECT IS PREFERRED OVER OMITTING.
3. Values MUST be detailed Markdown study notes preserving all facts from the original text.
4. Omit subjects with no relevant data.
5. Keep Markdown values concise — use bullet points where appropriate to avoid token overflow.

RAW TEXT PART {index + 1}:
{chunk_text}

OUTPUT (raw JSON only):"""

    result_text = ""
    try:
        client = genai.Client(api_key=api_key)
        response = await asyncio.wait_for(
            client.aio.models.generate_content(
                model='gemini-2.5-flash',
                contents=prompt,
                config=genai_types.GenerateContentConfig(
                    max_output_tokens=8192,
                )
            ),
            timeout=60.0
        )
        result_text = response.text.strip() if response.text else ""
    except Exception as gError:
        print(f"Gemini Chunk {index + 1} Failed: {gError}. Initiating OpenRouter Fallback...")
        openrouter_key = os.environ.get("OPENROUTER_API_KEY")
        if openrouter_key:
            try:
                async with httpx.AsyncClient() as http_or:
                    or_resp = await http_or.post(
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
            default_fallback_subject = valid_subjects[0] if valid_subjects else "Current Affairs"
            for raw_k, val in parsed.items():
                if not val or not str(val).strip():
                    continue
                matched_subject = map_key_to_allowed_subject(raw_k, valid_subjects)
                if not matched_subject:
                    matched_subject = default_fallback_subject
                
                if matched_subject not in sanitized:
                    sanitized[matched_subject] = str(val)
                else:
                    sanitized[matched_subject] += "\n\n" + str(val)
            return sanitized

        print(f"Chunk {index + 1} returned non-dict: {type(parsed)}")
        return {}
    except Exception as e:
        print(f"Chunk {index + 1} JSON parsing failed: {type(e).__name__}: {e}")
        return {}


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
        update_job_progress(job_id, 100, "Loaded fully formatted notes from Server Cache instantly!", state="Completed")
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
            
            await set_pdf_cache(buffer, 'raw_text', extracted_text)
        except HTTPException:
            raise
        except Exception as e:
            update_job_progress(job_id, 0, f"Text extraction failed: {str(e)}", state="Failed")
            raise HTTPException(status_code=500, detail=f"PDF extraction failed: {str(e)}")

    # Cap at 8 chunks — sample evenly across the full document so we always
    # cover the beginning, middle and end rather than just the first 8 sections.
    MAX_CHUNKS = 8
    MAX_CHUNK_LENGTH = 60_000  # 60K chars → safe JSON output within 8192 token limit
    raw_chunks = [extracted_text[i : i + MAX_CHUNK_LENGTH]
                  for i in range(0, len(extracted_text), MAX_CHUNK_LENGTH)]

    if len(raw_chunks) > MAX_CHUNKS:
        step = len(raw_chunks) / MAX_CHUNKS
        text_chunks = [raw_chunks[int(i * step)] for i in range(MAX_CHUNKS)]
        print(f"PDF has {len(raw_chunks)} chunks — sampling {MAX_CHUNKS} evenly.")
    else:
        text_chunks = raw_chunks

    api_key = settings.GEMINI_API_KEY or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        return {
            "chunks": {
                "Economy": "Mock Economy data since API key is missing. " + extracted_text[:100],
                "History": "Mock History data since API key is missing."
            }
        }

    # Process all chunks in parallel and update progress dynamically as they finish.
    completed_chunks = 0
    total_chunks = len(text_chunks)

    async def process_chunk_with_progress(chunk, index, api_key, allowed_subjects_str):
        nonlocal completed_chunks
        res = await process_chunk(chunk, index, api_key, allowed_subjects_str)
        completed_chunks += 1
        pct = 15 + int((completed_chunks / total_chunks) * 75)
        update_job_progress(job_id, pct, f"Processing subject categories... ({completed_chunks}/{total_chunks} sections done)", state="Formatting")
        print(f"  Split PDF Chunk {completed_chunks}/{total_chunks} done → {pct}%")
        return res

    print(f"Processing {total_chunks} chunks in parallel with dynamic progress tracking...")
    tasks = [process_chunk_with_progress(chunk, i, api_key, allowed_subjects) for i, chunk in enumerate(text_chunks)]
    results = await asyncio.gather(*tasks)

    # Matrix Merging
    merged_chunks = {}
    for chunk_obj in results:
        if not chunk_obj:
            continue
        for subject, content in chunk_obj.items():
            if isinstance(content, str) and len(content.strip()) > 10:
                if subject not in merged_chunks:
                    merged_chunks[subject] = content
                else:
                    merged_chunks[subject] += "\n\n" + content

    if not merged_chunks:
        if extracted_text and len(extracted_text.strip()) > 50:
            print("PDF Split produced empty subject dict; placing document text into General Studies fallback.")
            merged_chunks = {"General Studies": extracted_text[:100_000]}
        else:
            update_job_progress(job_id, 0, "AI could not extract subject categories from this document.", state="Failed")
            raise HTTPException(status_code=500, detail="AI failed to extract any relevant subject categories from the document.")

    update_job_progress(job_id, 100, "Extraction complete!", state="Completed")
    await set_pdf_cache(buffer, 'ai_split', merged_chunks)
    return {"chunks": merged_chunks}


async def process_single_pdf_chunk(chunk_text: str, index: int, api_key: str):
    prompt = f"""You are an expert UPSC instructor. I have extracted raw text from a PDF study document. 
Your job is to read the raw, messy text and instantly clean it up into highly readable, structurally brilliant Markdown Study Notes.

CRITICAL INSTRUCTION: DO NOT summarize the content into short key points. You MUST retain all the comprehensive paragraphs, detailed explanations, and factual depths natively present in the text. 
Convert the messy raw text into fully comprehensive, highly detailed readable textbook-style notes.

Format using:
- # Main Headers
- ## Sub-Topics
- Keep full paragraphs and detailed explanations intact.
- **Bold** critical keywords.

DO NOT hallucinate information not present in the text. Simply clean up and structure the messiness of the raw PDF extraction into a beautiful, highly detailed Markdown textbook chapter for a student.

RAW EXTRACT PART {index + 1}:
{chunk_text}"""

    try:
        client = genai.Client(api_key=api_key)
        response = await asyncio.wait_for(
            client.aio.models.generate_content(
                model='gemini-2.5-flash',
                contents=prompt,
                config=genai_types.GenerateContentConfig(
                    max_output_tokens=8192,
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
        update_job_progress(job_id, 100, "Loaded formatted notes from Server Cache instantly!", state="Completed", extracted_text=cached_ai)
        complete_note_extraction(note_id, cached_ai, title=pdf.filename)
        asyncio.create_task(cleanup_job(job_id))
        return {"text": cached_ai}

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

    # Parallel chunking strategy (massively reduces total turnaround time)
    MAX_CHUNKS = 8
    MAX_CHUNK_LENGTH = 60_000  # 60K chars to stay safely within limits
    raw_chunks = [extracted_text[i : i + MAX_CHUNK_LENGTH]
                  for i in range(0, len(extracted_text), MAX_CHUNK_LENGTH)]

    if len(raw_chunks) > MAX_CHUNKS:
        step = len(raw_chunks) / MAX_CHUNKS
        text_chunks = [raw_chunks[int(i * step)] for i in range(MAX_CHUNKS)]
        print(f"PDF has {len(raw_chunks)} chunks — sampling {MAX_CHUNKS} evenly.")
    else:
        text_chunks = raw_chunks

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

    print(f"Processing {total_chunks} chunks in parallel for Single PDF...")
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
        response_text = "\n\n---\n\n".join(valid_results)

    update_job_progress(job_id, 100, "Extraction complete!", state="Completed", extracted_text=response_text)
    complete_note_extraction(note_id, response_text, title=pdf.filename)
    await set_pdf_cache(buffer, 'ai_general', response_text)
    asyncio.create_task(cleanup_job(job_id))
    return {
        "text": response_text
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
        update_job_progress(job_id, 100, "Loaded formatted notes from Server Cache instantly!", state="Completed", extracted_text=cached_ai)
        complete_note_extraction(note_id, cached_ai, title=document.filename)
        asyncio.create_task(cleanup_job(job_id))
        return {"text": cached_ai}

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

    MAX_CHUNKS = 8
    MAX_CHUNK_LENGTH = 60_000 
    raw_chunks = [extracted_text[i : i + MAX_CHUNK_LENGTH]
                  for i in range(0, len(extracted_text), MAX_CHUNK_LENGTH)]

    if len(raw_chunks) > MAX_CHUNKS:
        step = len(raw_chunks) / MAX_CHUNKS
        text_chunks = [raw_chunks[int(i * step)] for i in range(MAX_CHUNKS)]
        print(f"DOCX has {len(raw_chunks)} chunks — sampling {MAX_CHUNKS} evenly.")
    else:
        text_chunks = raw_chunks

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
        response_text = "\n\n---\n\n".join(valid_results)

    update_job_progress(job_id, 100, "Extraction complete!", state="Completed", extracted_text=response_text)
    complete_note_extraction(note_id, response_text, title=document.filename)
    await set_pdf_cache(buffer, 'ai_general', response_text)
    asyncio.create_task(cleanup_job(job_id))
    return {
        "text": response_text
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

    prompt = "Extract and meticulously format the handwritten notes inside this document explicitly into clean markdown. Maintain its academic tone entirely. Ignore crossed-out text. Utilize structural headers and bullet points where logically derived from the handwriting structure."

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
    openrouter_key = os.environ.get("OPENROUTER_API_KEY")
    
    if not api_key and not openrouter_key:
        raise HTTPException(status_code=500, detail="Both Google API and OpenRouter API keys are missing.")

    client = genai.Client(api_key=api_key) if api_key else None

    # 4. Pillar 4: 2-Stage Pipeline (Headline Screening -> Deep Synthesis)
    synthesis_payload = filtered_text
    paragraphs = [p.strip() for p in filtered_text.split("\n\n") if len(p.strip()) > 50]

    if client and len(paragraphs) > 12:
        try:
            previews = [f"[{i+1}] {p[:150]}..." for i, p in enumerate(paragraphs)]
            preview_block = "\n".join(previews)
            stage1_prompt = f"""You are a UPSC Examiner analyzing article headlines/openers from {req.provider}:
{preview_block}

Select the top 10 to 12 most critical article numbers for UPSC Mains examination."""
            
            stage1_resp = await asyncio.wait_for(
                client.aio.models.generate_content(
                    model='gemini-2.5-flash',
                    contents=stage1_prompt,
                    config=genai_types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema={'type': 'array', 'items': {'type': 'integer'}}
                    )
                ),
                timeout=30.0
            )
            if stage1_resp.text:
                raw_s1 = stage1_resp.text.strip()
                if raw_s1.startswith("```"):
                    raw_s1 = re.sub(r'^```(?:json)?\s*', '', raw_s1, flags=re.IGNORECASE)
                    raw_s1 = re.sub(r'\s*```$', '', raw_s1).strip()
                selected_indices = json.loads(raw_s1)
                if isinstance(selected_indices, list) and len(selected_indices) >= 2:
                    valid_indices = []
                    for idx in selected_indices:
                        try:
                            val = int(idx)
                            if 1 <= val <= len(paragraphs):
                                valid_indices.append(val)
                        except (ValueError, TypeError):
                            continue
                    if valid_indices:
                        selected_paragraphs = [paragraphs[i-1] for i in valid_indices]
                        synthesis_payload = "\n\n".join(selected_paragraphs)
                        print(f"[Pillar 4] Stage 1 screened {len(paragraphs)} articles down to top {len(selected_paragraphs)} selected articles.")
        except Exception as stage1_err:
            print(f"[Pillar 4 Stage 1 Warning] {stage1_err}. Proceeding with full filtered payload.")
            synthesis_payload = filtered_text

    # 5. Pillar 3 & Stage 2: Deep Synthesis with Native responseSchema
    prompt = f"""You are a top-tier UPSC Civil Services Examiner analyzing today's {req.provider}. 
Extract between 10 and 12 distinct, high-yield UPSC topics from this pre-filtered text. Do not return any fewer than 10 topics, and do not return more than 12 topics.

CRITICAL MANDATORY LENGTH & DEPTH REQUIREMENTS:
For EVERY extracted topic/block, write an EXTREMELY DETAILED, EXHAUSTIVE, ACADEMIC UPSC MASTER MENTOR ANALYSIS of ~3,500 TO 4,000 WORDS. Expand each section thoroughly with academic depth, historical context, constitutional provisions, data metrics, and comprehensive exam relevance.

You MUST include ALL 5 of the following structured sections with sub-headings and detailed bullet points in the 'content' string for EVERY topic:

### Context & Deep Background (750-900 words)
Provide a comprehensive multi-paragraph explanation of the news event, key ministries/departments involved, international/national triggers, and detailed contextual background.

### Key Technical Highlights & Data Points (900-1100 words)
Provide 15 to 20 exhaustive, data-rich bullet points detailing facts, key metrics, government allocations, and core mechanisms. Bold key terms at the start of every bullet point (e.g. * **Operational Scope & Jurisdiction**: ...).

### Constitutional, Legal & Policy Framework (800-950 words)
Detailed multi-paragraph legal and historical breakdown covering specific Articles of the Indian Constitution, Acts of Parliament, Supreme Court judgments (with landmark case names), and committee recommendations (e.g. Sarkaria, Punchhi, 2nd ARC).

### Comparative & Analytical Breakdown (500-600 words)
Exhaustive analytical comparison discussing socio-economic impacts, administrative bottlenecks, policy trade-offs, and global best practices.

### UPSC Exam Relevance & Key Takeaways (550-650 words)
Exhaustive exam breakdown mapping the topic to GS Paper I/II/III/IV, listing 10 specific Prelims MCQ angles, and 10 high-yield Mains answer writing arguments with keywords.

Write with maximum analytical detail, depth, and academic rigor."""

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
            timeout=270.0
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
                if _HAS_JSON_REPAIR:
                    parsed = _json_repair.loads(result_text)
                else:
                    raise json_err

            if isinstance(parsed, dict) and "results" in parsed:
                parsed_results = parsed["results"]
            elif isinstance(parsed, list):
                parsed_results = parsed
    except Exception as gError:
        print(f"Gemini Processing Failed: {gError}. Initiating OpenRouter Fallback...")
        if not openrouter_key:
            raise HTTPException(status_code=500, detail=f"Gemini Validation Crash: {gError}. No OpenRouter fallback available.")
            
        or_prompt = f"""You are a top-tier UPSC Civil Services Examiner analyzing today's {req.provider}. 
Extract EXACTLY 10 distinct, high-yield UPSC topics from this pre-filtered text. Do not return any fewer than 10 articles.

CRITICAL MANDATORY LENGTH & DEPTH REQUIREMENTS:
For EVERY extracted topic/block, write an EXHAUSTIVE, IN-DEPTH UPSC MASTER MENTOR ANALYSIS of ~1,000 TO 1,200 WORDS.

You MUST include ALL 5 of the following structured sections with sub-headings and detailed bullet points in the 'content' string for EVERY topic:

### Context & Deep Background (200-250 words)
### Key Technical Highlights & Data Points (250-300 words)
### Constitutional, Legal & Policy Framework (250-300 words)
### Comparative & Analytical Breakdown (150-180 words)
### UPSC Exam Relevance & Key Takeaways (150-180 words)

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
                    timeout=270.0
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

    system_instruction = f"""You are a high-efficiency UPSC Subject Classifier and Note Summarizer.
Your task is to take the extracted PDF document text and segregate ALL its key concepts into individual subject notes strictly matching the allowed Notes Tracker subjects.

ALLOWED CORE SUBJECTS: {allowed_core_str}
ALLOWED OPTIONAL SUBJECTS: {allowed_opt_str}

RULES:
1. ONLY produce subject notes for subjects actually present in the document.
2. Subject field MUST strictly match one of the allowed subjects listed above. Do not invent new subject names.
3. For each subject, provide a clean descriptive title, rich comprehensive Markdown notes (with headers, bullet points, and key terms in bold), and relevant tags (e.g. ["polity", "constitution"]).
4. "categoryType" MUST be one of "core", "optional", or "other" depending on which list the subject belongs to.
5. Do NOT output fluff or redundant filler. Focus on high-yield exam facts, concepts, and analytical points."""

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

