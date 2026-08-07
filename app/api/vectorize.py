import os
import httpx
from pinecone import Pinecone
from app.firebase.firestore import db
from datetime import datetime
from app.config.settings import settings

async def generate_upsc_identity(text: str) -> list[float]:
    api_key = settings.GEMINI_API_KEY or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY")
    if not api_key:
        raise Exception("Missing Native Google API Credentials.")
    
    task_text = f"Represent this UPSC academic sentence for retrieval: {text}"
    # gemini-embedding-001 natively supports outputDimensionality 3072 on v1 API
    url = f"https://generativelanguage.googleapis.com/v1/models/gemini-embedding-001:embedContent?key={api_key}"
    
    async with httpx.AsyncClient() as client:
        response = await client.post(url, json={
            "model": "models/gemini-embedding-001",
            "content": {"parts": [{"text": task_text}]},
            "outputDimensionality": 3072
        })
        
        if response.status_code != 200:
            raise Exception(f"Native Embedding Fetch Failed: {response.text[:100]}")
            
        data = response.json()
        values = data.get("embedding", {}).get("values")
        if not values:
            raise Exception("No vector sequences extracted natively.")
        return values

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

