import os
import asyncio
from datetime import datetime
from pinecone import Pinecone
from app.firebase.firestore import db
from app.api.vectorize import generate_upsc_identity
from app.api.admin import rag_sync_endpoint, RagSyncRequest

async def run_e2e_test():
    print("🚀 Starting E2E RAG Pipeline Test...")
    
    # 1. Get User ID for business8281@gmail.com
    users_ref = db.collection('users').where('email', '==', 'business8281@gmail.com').limit(1).get()
    if not users_ref:
        print("User not found in DB! Using a mock UID.")
        test_uid = "test_business8281_uid"
    else:
        test_uid = users_ref[0].id
        print(f"Found User ID: {test_uid}")

    pc = Pinecone(api_key=os.environ.get('PINECONE_API_KEY'))
    vault_idx = pc.Index('cloud-vault')
    affairs_idx = pc.Index('current-affairs')
    
    test_context = "The Governor of a State is appointed by the President by warrant under his hand and seal (Article 155). This is a critical constitutional provision ensuring federal balance."
    
    # 2. Upload Fake "Mahalakshi PDF" chunks to Vault
    print("📦 Uploading Mahalakshi PDF chunks to Cloud Vault...")
    base_id = "fake_mahalakshi_doc"
    
    # Create the master document in Firestore so admin.py validates it
    db.collection('cloud_notes').document(base_id).set({
        "id": base_id,
        "userId": test_uid,
        "title": "Mahalakshi Polity Guide",
        "isStaged": True,
        "type": "vault"
    })
    
    chunk_vectors = []
    
    for i in range(3):
        text = f"Chapter {i+1}: {test_context} - Section {i}"
        vec = await generate_upsc_identity(text)
        chunk_vectors.append({
            "id": f"{base_id}_chunk_{i}",
            "values": vec,
            "metadata": {
                "userId": test_uid,
                "title": "Mahalakshi Polity Guide",
                "source": "Mahalakshi PDF",
                "type": "vault",
                "content": text,
                "chunk_index": i,
                "isStaged": True,
                "createdAt": datetime.utcnow().isoformat()
            }
        })
    
    vault_idx.upsert(vectors=chunk_vectors)
    
    # 3. Upload Fake Global News
    print("📰 Uploading Fake Global News to Current Affairs...")
    news_id = "fake_global_news_1"
    news_text = f"Supreme Court rules on Governor's powers, citing Article 155 in a landmark judgement. {test_context}"
    news_vec = await generate_upsc_identity(news_text)
    
    affairs_idx.upsert(vectors=[{
        "id": news_id,
        "values": news_vec,
        "metadata": {
            "title": "The Hindu: Governor Powers Debated",
            "source": "The Hindu",
            "content": news_text,
            "publishDate": datetime.utcnow().isoformat()
        }
    }])
    
    # 4. Create a Note Tracker Note in Firestore
    print("📝 Creating Tracker Note in Firestore...")
    note_id = "test_tracker_note_123"
    note_text = f"My notes on executive powers: {test_context}"
    note_vec = await generate_upsc_identity(note_text)
    
    note_ref = db.collection('cloud_notes').document(note_id)
    note_ref.set({
        "id": note_id,
        "userId": test_uid,
        "title": "Polity: The Governor",
        "content": note_text,
        "tags": ["Polity", "Governor", "Constitution"],
        "isStaged": False,
        "lastSyncDate": 0,
        "type": "note",
        "embedding": note_vec
    })
    
    # Wait briefly for Pinecone to index
    print("⏳ Waiting 10s for Pinecone to index vectors...")
    await asyncio.sleep(10)
    
    # 5. Execute the RAG Pipeline
    print("⚙️ Running RAG Pipeline Sync...")
    await rag_sync_endpoint(RagSyncRequest())
    
    # 6. Verify Results
    print("✅ Verifying Updates...")
    updated_note = note_ref.get().to_dict()
    updates = updated_note.get("updatesList", [])
    
    print(f"Found {len(updates)} total updates attached to the note!")
    
    vault_updates = [u for u in updates if u.get("type") == "vault"]
    news_updates = [u for u in updates if u.get("type") == "news"]
    
    print(f"Raw Vault Updates: {len(vault_updates)}")
    print(f"Global News Updates: {len(news_updates)}")
    
    success = True
    if len(vault_updates) != 1:
        print("❌ FAILED: Expected exactly 1 merged Vault update (Mahalakshi), but got", len(vault_updates))
        success = False
    else:
        print("✅ SUCCESS: The 3 Mahalakshi chunks were perfectly merged into 1 card!")
        
    if len(news_updates) < 1:
        print("❌ FAILED: Global News was missing!")
        success = False
    else:
        print("✅ SUCCESS: Global News was attached properly!")
        
    # 7. Cleanup
    print("🧹 Cleaning up fake data...")
    note_ref.delete()
    db.collection('cloud_notes').document(base_id).delete()
    vault_idx.delete(ids=[f"{base_id}_chunk_{i}" for i in range(3)])
    affairs_idx.delete(ids=[news_id])
    
    if success:
        print("🎉 E2E PIPELINE IS WORKING PERFECTLY! 🎉")
    else:
        print("⚠️ Pipeline requires fixes.")

if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(".env")
    asyncio.run(run_e2e_test())
