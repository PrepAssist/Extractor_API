from fastapi import APIRouter, UploadFile, File, HTTPException, Form
from typing import Optional
import asyncio
import hashlib
import json
import os
import base64
import fitz  # PyMuPDF
from google import genai
from google.genai import types as genai_types
from datetime import datetime
from pydantic import BaseModel

from app.firebase.firestore import db
from app.firebase.storage import bucket
from app.config.settings import settings
import uuid
import mimetypes
import requests

router = APIRouter(prefix="/extract/advanced", tags=["Advanced Extraction"])

def update_job_progress(job_id: Optional[str], progress: int, status: str):
    if not job_id or not db:
        return
    try:
        db.collection("extraction_jobs").document(job_id).set({
            "progress": progress,
            "status": status,
            "updatedAt": datetime.utcnow().isoformat()
        }, merge=True)
    except Exception as e:
        print(f"[Progress Update Failed] {e}")
class OCRRequest(BaseModel):
    base64Image: str
    jobId: Optional[str] = None
    noteId: Optional[str] = None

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
    if not db:
        print("[PDF CACHE WARN] Firestore DB not initialized.")
        return None
        
    hash_str = get_pdf_hash(buffer)
    doc_id = f"{hash_str}_{cache_type}"
    
    try:
        doc_ref = db.collection('global_pdf_cache').document(doc_id)
        doc = doc_ref.get()
        if doc.exists:
            print(f"[PDF CACHE HIT] Successfully retrieved cached {cache_type} data for PDF {hash_str[:8]}...")
            return doc.to_dict().get('payload')
        print(f"[PDF CACHE MISS] No cached {cache_type} data for PDF {hash_str[:8]}...")
        return None
    except Exception as e:
        print(f"[PDF CACHE ERROR] Failed to read from global cache: {e}")
        return None

async def set_pdf_cache(buffer: bytes, cache_type: str, payload: dict | str):
    if not db:
        print("[PDF CACHE WARN] Firestore DB not initialized. Skipping cache write.")
        return
        
    hash_str = get_pdf_hash(buffer)
    doc_id = f"{hash_str}_{cache_type}"
    
    try:
        doc_ref = db.collection('global_pdf_cache').document(doc_id)
        doc_ref.set({
            'hash': hash_str,
            'type': cache_type,
            'payload': payload,
            'createdAt': datetime.utcnow()
        })
        print(f"[PDF CACHE WRITE] Successfully cached {cache_type} data for PDF {hash_str[:8]}...")
    except Exception as e:
        print(f"[PDF CACHE ERROR] Failed to write to global cache: {e}")


async def process_chunk(chunk_text: str, index: int, api_key: str):
    prompt = f"""You are an expert UPSC instructor and data extraction AI.
I have extracted raw text from PART {index + 1} of a massive PDF study document.
Your job is to read this specific text chunk and automatically categorize all relevant information into the following Core Subjects:
"Geography", "History", "Art & Culture", "Economy", "Environment", "Polity", "Science and Technology".

CRITICAL INSTRUCTION: DO NOT summarize the content into short key points. You MUST retain all the comprehensive paragraphs, detailed explanations, and factual depths natively present in the text. 
Convert the messy raw text into fully comprehensive, highly detailed readable textbook-style notes for each subject.

Rules:
1. For each piece of information, classify it into ONE of those subjects.
2. Group all facts belonging to the same subject together.
3. For each subject that has data, write a beautifully detailed Markdown study note retaining the full original context and paragraphs. Format using # Main Headers, ## Sub-Topics, and **Bold** keywords. Do NOT reduce everything to tiny bullet points.
4. Output your response strictly as a valid JSON object. DO NOT output markdown code blocks wrapping the JSON. Just output raw JSON.
5. The JSON keys MUST be exactly from the allowed subjects list. If a subject has no relevant data in this specific text chunk, do not include that key.
6. The JSON values MUST be the formatted Markdown strings.

RAW EXTRACT PART {index + 1}:
{chunk_text}"""

    try:
        api_key = settings.OPENROUTER_API_KEY or os.environ.get("OPENROUTER_API_KEY")
        if not api_key:
            return {}
            
        headers = {"Authorization": f"Bearer {api_key}"}
        resp = requests.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json={
            "model": "google/gemini-2.5-flash",
            "messages": [{"role": "user", "content": prompt}]
        }, timeout=120)
        
        if resp.status_code != 200:
            print(f"OpenRouter chunk {index + 1} processing failed: {resp.text}")
            return {}
            
        response_text = resp.json().get("choices", [{}])[0].get("message", {}).get("content", "")
        
        result_text = response_text.strip() if response_text else ""
        
        if result_text.startswith("```json"):
            result_text = result_text[7:]
        if result_text.startswith("```"):
            result_text = result_text[3:]
        if result_text.endswith("```"):
            result_text = result_text[:-3]
            
        return json.loads(result_text.strip())
    except Exception as e:
        print(f"Chunk {index + 1} processing failed: {e}")
        return {}


@router.post("/pdf-split")
async def extract_pdf_split(pdf: UploadFile = File(...)):
    if not pdf.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="File must be a PDF")
        
    buffer = await pdf.read()

    extracted_text = await get_pdf_cache(buffer, 'raw_text')
    
    if not extracted_text:
        try:
            extracted_text = extract_raw_text(buffer)
            if not extracted_text or len(extracted_text.strip()) < 50:
                raise HTTPException(status_code=400, detail="No readable text found. Ensure the PDF is not purely scanned images without OCR.")
            
            await set_pdf_cache(buffer, 'raw_text', extracted_text)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"PDF extraction failed: {str(e)}")

    # Parallel Chunk Engine
    MAX_CHUNK_LENGTH = 50000
    text_chunks = []
    for i in range(0, len(extracted_text), MAX_CHUNK_LENGTH):
        text_chunks.append(extracted_text[i : i + MAX_CHUNK_LENGTH])

    api_key = settings.GEMINI_API_KEY
    if not api_key:
        return {
            "chunks": {
                "Economy": "Mock Economy data since API key is missing. " + extracted_text[:100],
                "History": "Mock History data since API key is missing."
            }
        }

    print(f"Processing {len(text_chunks)} chunks in parallel...")
    tasks = [process_chunk(chunk, i, api_key) for i, chunk in enumerate(text_chunks)]
    results = await asyncio.gather(*tasks)

    # Matrix Merging
    merged_chunks = {}
    for chunk_obj in results:
        for subject, content in chunk_obj.items():
            if isinstance(content, str) and len(content.strip()) > 10:
                if subject not in merged_chunks:
                    merged_chunks[subject] = content
                else:
                    merged_chunks[subject] += "\n\n" + content

    if not merged_chunks:
        raise HTTPException(status_code=500, detail="AI failed to extract any relevant subject categories from the document.")

    await set_pdf_cache(buffer, 'ai_split', merged_chunks)
    return {"chunks": merged_chunks}


@router.post("/pdf")
async def extract_pdf_general(pdf: UploadFile = File(...), job_id: Optional[str] = Form(None), note_id: Optional[str] = Form(None)):
    if not pdf.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="File must be a PDF")
        
    update_job_progress(job_id, 10, "Initializing and caching document...")
    buffer = await pdf.read()
    
    doc_id = job_id or str(uuid.uuid4())
    storage_path = f"uploads/pdfs/{doc_id}.pdf"
    
    # 1. Upload to Firebase Storage
    if bucket:
        try:
            blob = bucket.blob(storage_path)
            blob.upload_from_string(buffer, content_type="application/pdf")
        except Exception as e:
            print(f"[Storage Warning] Could not upload to Firebase Storage: {e}")
            
    # 2. Create Firestore Metadata
    doc_ref = None
    if db:
        try:
            doc_ref = db.collection("documents").document(doc_id)
            doc_ref.set({
                "documentId": doc_id,
                "filename": pdf.filename,
                "storagePath": storage_path,
                "status": "extracting",
                "createdAt": datetime.utcnow()
            })
        except Exception as e:
            print(f"[Firestore Warning] Could not create metadata: {e}")

    update_job_progress(job_id, 30, "Extracting raw text using OCR pipeline...")
    try:
        extracted_text = extract_raw_text(buffer)
        if not extracted_text or len(extracted_text.strip()) < 50:
            raise HTTPException(status_code=400, detail="No readable text found. Ensure the PDF is not purely scanned images without OCR.")
    except Exception as e:
        update_job_progress(job_id, 0, f"Failed: {str(e)}")
        raise HTTPException(status_code=500, detail=f"PDF extraction failed: {str(e)}")

    if len(extracted_text) > 400000:
        extracted_text = extracted_text[:400000]

    api_key = settings.OPENROUTER_API_KEY or os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        return {
            "text": "Mock Extraction text since OpenRouter API Key is missing.\n\n" + extracted_text[:500]
        }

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

    RAW EXTRACT:
    {extracted_text}"""

    update_job_progress(job_id, 60, "AI is structuring and formatting Markdown...")


    try:
        headers = {"Authorization": f"Bearer {api_key}"}
        resp = requests.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json={
            "model": "google/gemini-2.5-flash",
            "messages": [{"role": "user", "content": prompt}]
        }, timeout=180)
        
        if resp.status_code != 200:
            raise Exception(f"OpenRouter Error: {resp.text}")
            
        response_text = resp.json().get("choices", [{}])[0].get("message", {}).get("content", "")
        await set_pdf_cache(buffer, 'ai_markdown', response_text)
        
        # 3. Update Firestore Metadata
        if doc_ref:
            try:
                doc_ref.update({
                    "status": "completed",
                    "extractedTextLength": len(response_text),
                    "completedAt": datetime.utcnow()
                })
            except Exception as e:
                print(f"[Firestore Warning] Could not update metadata: {e}")
            
        update_job_progress(job_id, 100, "Extraction complete!")
        complete_note_extraction(note_id, response_text, title=pdf.filename)
        return {
            "text": response_text
        }
    except Exception as e:
        update_job_progress(job_id, 0, f"AI generation failed: {str(e)}")
        complete_note_extraction(note_id, f"Extraction Failed: {str(e)}")
        raise HTTPException(status_code=500, detail=f"AI generation failed: {str(e)}")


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

    api_key = settings.OPENROUTER_API_KEY or os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="OPENROUTER API Key missing")

    prompt = "Extract and meticulously format the handwritten notes inside this document explicitly into clean markdown. Maintain its academic tone entirely. Ignore crossed-out text. Utilize structural headers and bullet points where logically derived from the handwriting structure."

    try:
        headers = {"Authorization": f"Bearer {api_key}"}
        payload = {
            "model": "google/gemini-2.5-flash",
            "messages": [
                {
                    "role": "user", 
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64_data}"}}
                    ]
                }
            ]
        }
        resp = requests.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json=payload, timeout=60)
        
        if resp.status_code != 200:
            raise Exception(f"OpenRouter Error: {resp.text}")
            
        extracted_text = resp.json().get("choices", [{}])[0].get("message", {}).get("content", "").strip()
        if not extracted_text:
            raise Exception("Vision Core failed to render text from the visual payload array.")
            
        update_job_progress(req.jobId, 100, "OCR Extraction complete!")
        complete_note_extraction(req.noteId, extracted_text)
        return {"text": extracted_text}
    except Exception as e:
        update_job_progress(req.jobId, 0, f"Failed: {str(e)}")
        complete_note_extraction(req.noteId, f"OCR Failed: {str(e)}")
        raise HTTPException(status_code=500, detail=f"OCR processing failed: {str(e)}")
