import os
import tempfile
import traceback
from firebase_admin import firestore, storage
from app.parsers.pdf.parser import extract_pdf
from app.pinecone.client import pc
from app.config.settings import settings
from app.embeddings.generator import generate_embedding
import fitz

def chunk_text(text: str, chunk_size: int = 800) -> list[str]:
    chunks = []
    # simple character based chunking, can be improved later
    for i in range(0, len(text), chunk_size):
        chunk = text[i:i+chunk_size].strip()
        if len(chunk) >= 50:
            chunks.append(chunk)
    return chunks

async def process_xray_ingest_job(job_id: str, subject: str):
    db = firestore.client()
    job_ref = db.collection("admin_jobs").document(job_id)
    
    try:
        job_ref.update({"status": "extracting", "progress": 10})
        
        # 1. Download file from Firebase Storage
        bucket = storage.bucket()
        blob = bucket.blob(f"admin_jobs/{job_id}.pdf")
        
        if not blob.exists():
            raise Exception(f"File admin_jobs/{job_id}.pdf not found in storage.")
            
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as temp_pdf:
            blob.download_to_filename(temp_pdf.name)
            temp_path = temp_pdf.name
            
        # 2. Extract Text
        job_ref.update({"status": "extracting", "progress": 20})
        
        full_text = ""
        try:
            # Native PyMuPDF fast extraction
            doc = fitz.open(temp_path)
            for page in doc:
                full_text += page.get_text() + "\n"
        except Exception as e:
            print("PyMuPDF failed, attempting fallback...", e)
            document = extract_pdf(temp_path)
            full_text = document.get("plain_text", document.get("markdown", ""))
            
        if not full_text or len(full_text.strip()) < 50:
            # Heavy Fallback (Gemini Vision)
            from google import genai
            from google.genai import types as genai_types
            api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
            client = genai.Client(api_key=api_key)
            with open(temp_path, "rb") as f:
                pdf_bytes = f.read()
                
            prompt = "Extract absolutely all text mechanically from this academic PDF document exactly matching its linear layout natively. Do not summarize, skip, or format using markdown. Process and extract raw content seamlessly across every page."
            
            response = await client.aio.models.generate_content(
                model='gemini-3.5-flash-lite',
                contents=[
                    prompt,
                    genai_types.Part.from_bytes(
                        data=pdf_bytes,
                        mime_type='application/pdf',
                    )
                ]
            )
            full_text = response.text
            
        if not full_text or len(full_text.strip()) < 50:
             raise Exception("Extraction yielded insufficient matrices. Document may be purely blank.")
        
        # 3. Chunk Text
        job_ref.update({"status": "chunking", "progress": 40})
        raw_chunks = chunk_text(full_text, 800)
        
        # 4. Embed & Pinecone Upsert
        job_ref.update({"status": "embedding", "progress": 50})
        
        from app.services.embedding_service import embedding_service
        import uuid
        from datetime import datetime
        
        vectors = []
        for i, chunk in enumerate(raw_chunks):
            # Generate embedding
            vector_values = embedding_service.embed_xray(chunk)
            
            if len(vector_values) != settings.XRAY_DIMENSION:
                raise ValueError(
                    f"Expected {settings.XRAY_DIMENSION} dimensions for X-Ray textbook vector, got {len(vector_values)}"
                )

            # Prepare Pinecone record
            record_id = str(uuid.uuid4())
            vectors.append({
                "id": record_id,
                "values": vector_values,
                "metadata": {
                    "content": chunk,
                    "subject": subject.lower(),
                    "timestamp": datetime.utcnow().isoformat(),
                    "type": "reference_material",
                    "source_job": job_id
                }
            })
            
            # Upsert in batches of 100
            if len(vectors) >= 100:
                pc.Index(settings.XRAY_INDEX).upsert(vectors=vectors)
                vectors = []
                
            progress = int(50 + ((i + 1) / len(raw_chunks)) * 40)
            if i % 10 == 0:  # Don't update firestore every single chunk to avoid quota issues
                job_ref.update({"status": "pinecone_upsert", "progress": progress})
                
        # Upsert remaining
        if len(vectors) > 0:
            pc.Index(settings.XRAY_INDEX).upsert(vectors=vectors)
            
        # 5. Cleanup & Complete
        os.unlink(temp_path)
        # We preserve the blob in Firebase Storage for later caching or reference
        
        job_ref.update({"status": "completed", "progress": 100})
        print(f"X-Ray Job {job_id} Completed successfully.")
        
    except Exception as e:
        traceback.print_exc()
        job_ref.update({"status": "error", "error": str(e)})
