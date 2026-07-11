import re

with open('app/api/extract_advanced.py', 'r') as f:
    content = f.read()

# Add imports
if 'import mammoth' not in content:
    content = content.replace('import fitz  # PyMuPDF', 'import fitz  # PyMuPDF\nimport mammoth\nimport io')

# Add extract_raw_docx_text helper
helper = """
def extract_raw_docx_text(buffer: bytes) -> str:
    docx_file = io.BytesIO(buffer)
    result = mammoth.extract_raw_text(docx_file)
    return result.value
"""
if 'def extract_raw_docx_text' not in content:
    # insert before router
    content = content.replace('router = APIRouter', helper + '\nrouter = APIRouter')

# Now find the end of extract_pdf_general to append extract_docx_general
# extract_pdf_general ends before `@router.post("/ocr")`
endpoint_code = """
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
            
    update_job_progress(job_id, 10, "Initializing and caching document...")
    buffer = await document.read()
    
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

    update_job_progress(job_id, 30, "Extracting raw text using Mammoth...")
    try:
        extracted_text = await asyncio.to_thread(extract_raw_docx_text, buffer)
        if not extracted_text or len(extracted_text.strip()) < 50:
            raise HTTPException(status_code=400, detail="No readable text found. Ensure the Word document contains text.")
    except Exception as e:
        update_job_progress(job_id, 0, f"Failed: {str(e)}")
        complete_note_extraction(note_id, f"Extraction Failed: {str(e)}")
        if bucket:
            try:
                await asyncio.to_thread(lambda: bucket.blob(storage_path).delete())
            except Exception as del_err:
                print(f"[Storage Cleanup Error] {del_err}")
        raise HTTPException(status_code=500, detail=f"DOCX extraction failed: {str(e)}")

    api_key = settings.GEMINI_API_KEY or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        return {
            "text": "Mock Extraction text since Google API Key is missing.\\n\\n" + extracted_text[:500]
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

    update_job_progress(job_id, 60, "AI is structuring notes in parallel...")

    completed_chunks = 0
    total_chunks = len(text_chunks)

    async def _process_with_progress(chunk, index, key):
        nonlocal completed_chunks
        res = await process_single_pdf_chunk(chunk, index, key)
        completed_chunks += 1
        pct = 60 + int((completed_chunks / total_chunks) * 35)
        update_job_progress(job_id, pct, f"Formatting notes... ({completed_chunks}/{total_chunks} sections done)")
        return res

    print(f"Processing {total_chunks} chunks in parallel for DOCX...")
    tasks = [_process_with_progress(chunk, i, api_key) for i, chunk in enumerate(text_chunks)]
    results = await asyncio.gather(*tasks)

    valid_results = [r for r in results if r]
    if not valid_results:
        update_job_progress(job_id, 0, "AI generation failed for all sections.")
        complete_note_extraction(note_id, "Extraction Failed: AI could not generate notes.")
        if bucket:
            try:
                await asyncio.to_thread(lambda: bucket.blob(storage_path).delete())
            except Exception as del_err:
                print(f"[Storage Cleanup Error] {del_err}")
        raise HTTPException(status_code=500, detail="AI generation failed for all sections. The document may be empty or corrupted.")

    response_text = "\\n\\n---\\n\\n".join(valid_results)

    update_job_progress(job_id, 100, "Extraction complete!")
    complete_note_extraction(note_id, response_text, title=document.filename)
    return {
        "text": response_text
    }
"""

if '@router.post("/docx")' not in content:
    content = content.replace('@router.post("/ocr")', endpoint_code + '\n\n@router.post("/ocr")')

with open('app/api/extract_advanced.py', 'w') as f:
    f.write(content)

