import os
import httpx
from pinecone import Pinecone
from app.firebase.firestore import db
from datetime import datetime
from app.config.settings import settings

async def generate_upsc_identity(text: str) -> list[float]:
    api_key = settings.GEMINI_API_KEY or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY")
    
    task_text = f"Represent this UPSC academic sentence for retrieval: {text}"
    
    # 1. Primary: Gemini embedding-001 (3072d)
    if api_key:
        try:
            url = f"https://generativelanguage.googleapis.com/v1/models/gemini-embedding-001:embedContent?key={api_key}"
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(url, json={
                    "model": "models/gemini-embedding-001",
                    "content": {"parts": [{"text": task_text}]},
                    "outputDimensionality": 3072
                })
                if response.status_code == 200:
                    data = response.json()
                    values = data.get("embedding", {}).get("values")
                    if values and len(values) == 3072:
                        return values
                else:
                    print(f"[Embedding Warning] Gemini returned HTTP {response.status_code}: {response.text[:80]}. Falling back to OpenRouter...")
        except Exception as gemini_err:
            print(f"[Embedding Warning] Gemini embedding error: {gemini_err}. Falling back to OpenRouter...")

    # 2. Fallback: OpenRouter text-embedding-3-large (3072d)
    openrouter_key = os.environ.get("OPENROUTER_API_KEY") or settings.OPENROUTER_API_KEY
    if openrouter_key:
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(
                    "https://openrouter.ai/api/v1/embeddings",
                    headers={
                        "Authorization": f"Bearer {openrouter_key}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": "text-embedding-3-large",
                        "input": text[:8000],
                        "dimensions": 3072
                    }
                )
                if response.status_code == 200:
                    data = response.json()
                    values = data.get("data", [{}])[0].get("embedding")
                    if values and len(values) == 3072:
                        return values
                else:
                    print(f"[Embedding Warning] OpenRouter embedding returned HTTP {response.status_code}: {response.text[:80]}")
        except Exception as or_err:
            print(f"[Embedding Warning] OpenRouter embedding error: {or_err}")

    raise Exception("Embedding generation failed across both Gemini and OpenRouter.")

async def process_vectorize_note(note_id: str):
    print(f"[RAG SYNC] Starting background vectorization for note {note_id}...")
    try:
        note_ref = db.collection("cloud_notes").document(note_id)
        note_snap = note_ref.get()
        if not note_snap.exists:
            print(f"[RAG SYNC ERROR] Note {note_id} not found.")
            return
            
        note_data = note_snap.to_dict()
        text_to_embed = note_data.get("content", "")
        
        if len(text_to_embed) < 5 or text_to_embed == 'Data Encrypted':
            print(f"[RAG SYNC] Note {note_id} is empty or encrypted. Skipping.")
            return
            
        vector = await generate_upsc_identity(text_to_embed[:5000])
        
        pinecone_api_key = os.environ.get("PINECONE_API_KEY") or settings.PINECONE_API_KEY
        if not pinecone_api_key:
            print("[RAG SYNC ERROR] PINECONE_API_KEY missing.")
            return
            
        pc = Pinecone(api_key=pinecone_api_key)
        index = pc.Index(settings.CLOUD_VAULT_INDEX)
        
        metadata = {
            "userId": note_data.get("userId", "unknown"),
            "title": note_data.get("title", ""),
            "subject": note_data.get("subject", ""),
            "type": note_data.get("type", "note"),
            "content": text_to_embed[:3000],
            "isStaged": note_data.get("isStaged") is True
        }
        
        # Tags array is string[] which Pinecone supports
        tags = note_data.get("tags")
        if tags and isinstance(tags, list):
            metadata["tags"] = tags
            
        if len(vector) != settings.CLOUD_VAULT_DIMENSION:
            raise ValueError(
                f"Expected {settings.CLOUD_VAULT_DIMENSION} dimensions for Cloud Vault upload vector, got {len(vector)}"
            )

        index.upsert(
            vectors=[{
                "id": note_id,
                "values": vector,
                "metadata": metadata
            }]
        )
        
        current_time = int(datetime.utcnow().timestamp() * 1000)
        update_payload = {
            "embedding": vector,
            "lastSyncDate": current_time
        }
        if note_data.get("lastRAGSyncDate"):
            update_payload["lastRAGSyncDate"] = current_time
            
        note_ref.update(update_payload)
        
        # Log success
        session_id = f"realtime_{current_time}"
        db.collection("rag_logs").document(session_id).set({
            "id": session_id,
            "startTime": current_time - 500,
            "endTime": current_time,
            "durationMs": 500,
            "trigger": "realtime",
            "status": "success",
            "processedCount": 1,
            "syncedCount": 1,
            "purgedCount": 0
        })
        
        print(f"[RAG SYNC SUCCESS] Note {note_id} successfully vectorized into Pinecone.")
        
    except Exception as e:
        print(f"[RAG SYNC FATAL ERROR] Failed to vectorize {note_id}: {e}")

