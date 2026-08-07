"""
Full RAG Pipeline — runs all Notes Tracker notes in one go from terminal.
Writes raw upload + global news updates directly to Firestore.
"""
import asyncio, os, json, time
from datetime import datetime
from dotenv import load_dotenv
load_dotenv('.env')

from app.firebase.firestore import db
from pinecone import Pinecone
from app.config.settings import settings

pc = Pinecone(api_key=os.environ.get('PINECONE_API_KEY') or settings.PINECONE_API_KEY)
OPENROUTER_API_KEY = os.environ.get('OPENROUTER_API_KEY') or settings.OPENROUTER_API_KEY

import httpx

async def verify_with_ai(note_text: str, match_text: str) -> bool:
    """Ask AI if the match is genuinely relevant to the note."""
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.post("https://openrouter.ai/api/v1/chat/completions", headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json"
            }, json={
                "model": "google/gemini-2.5-flash",
                "messages": [{
                    "role": "user",
                    "content": f"Does this update genuinely relate to the note? Answer only YES or NO.\n\nNOTE:\n{note_text[:400]}\n\nUPDATE:\n{match_text[:400]}"
                }],
                "max_tokens": 5
            })
            if res.status_code == 200:
                answer = res.json()["choices"][0]["message"]["content"].strip().upper()
                return "YES" in answer
    except:
        pass
    return True  # default accept if AI fails

async def process_note(note: dict, valid_raw_ids: set, affairs_index, vault_index) -> int:
    """Process one note: find raw upload + news matches, write to Firestore."""
    note_id = note.get('id')
    title = note.get('title', '')[:35]
    user_id = note.get('userId')

    emb = note.get('embedding')
    if isinstance(emb, str):
        try: emb = json.loads(emb)
        except: emb = None
    if not emb or len(emb) != 3072:
        print(f"  ⏭️  [{title}] No embedding — SKIP")
        return 0

    note_text = f"{note.get('title', '')}\n{note.get('content', '')[:500]}"

    try:
        # 1. Query current-affairs (global news)
        a_res = await asyncio.to_thread(affairs_index.query, vector=emb, top_k=5, include_metadata=True)
        # 2. Query cloud-vault (user raw uploads)
        v_res = None
        if user_id:
            v_res = await asyncio.to_thread(vault_index.query, vector=emb, top_k=20, filter={'userId': user_id}, include_metadata=True)
    except Exception as e:
        print(f"  ❌ [{title}] Pinecone error: {e}")
        return 0

    new_updates = []

    # Raw vault matches — at TOP
    if v_res:
        for m in v_res.get('matches', []):
            if m.get('score', 0) < 0.35: continue
            if m.get('id') == note_id: continue
            if m.get('id') not in valid_raw_ids: continue
            meta = m.get('metadata', {})
            if str(meta.get('title', '')).lower().startswith('[extracted]'): continue
            if str(meta.get('title', '')).lower().startswith('[extracting]'): continue
            new_updates.append({
                "id": m['id'],
                "title": meta.get('title', 'Personal Vault Note'),
                "excerpt": str(meta.get('content', meta.get('text', '')))[:500],
                "source": "Personal Vault — Raw Notes",
                "date": datetime.utcnow().strftime('%Y-%m-%d'),
                "score": round(m.get('score', 0), 3),
                "type": "vault"
            })

    # Global news matches — below vault
    for m in a_res.get('matches', []):
        if m.get('score', 0) < 0.55: continue
        meta = m.get('metadata', {})
        doc_id = m['id']
        
        # Lookup in Firestore current_affairs for complete content & rich title
        cf_doc = db.collection('current_affairs').document(doc_id).get()
        cf_data = cf_doc.to_dict() if cf_doc.exists else {}
        
        real_title = cf_data.get('title') or meta.get('title') or meta.get('headline') or 'Current Affairs Update'
        real_source = cf_data.get('source') or meta.get('source') or 'Global Current Affairs'
        real_date = cf_data.get('publishDate') or cf_data.get('publish_date') or meta.get('publish_date') or meta.get('publishDate') or datetime.utcnow().strftime('%Y-%m-%d')
        real_content = cf_data.get('content') or meta.get('content') or meta.get('text') or meta.get('summary') or ''
        
        # Skip if content is empty or just '...'
        if not real_content or real_content.strip() == '...':
            continue
            
        new_updates.append({
            "id": doc_id,
            "title": real_title,
            "excerpt": str(real_content)[:500],
            "content": str(real_content),
            "source": real_source,
            "date": real_date,
            "score": round(m.get('score', 0), 3),
            "type": "news"
        })

    if not new_updates:
        print(f"  ❌ [{title}] No matches")
        return 0

    # Merge with existing updates
    existing = note.get('updatesList', [])
    if not isinstance(existing, list): existing = []

    seen_ids = {u.get('id') for u in existing}
    truly_new = [u for u in new_updates if u.get('id') not in seen_ids]

    merged = existing + truly_new
    def is_vault_update(u):
        t = str(u.get('type', '')).lower()
        s = str(u.get('source', '')).lower()
        title = str(u.get('title', '')).lower()
        return t == 'vault' or 'vault' in s or 'raw notes' in s or '[personal vault]' in title or '[vault data]' in title

    merged.sort(key=lambda u: 0 if is_vault_update(u) else 1)

    # Write to Firestore safely
    try:
        db.collection('cloud_notes').document(note_id).update({
            'updatesList': merged,
            'hasUpdates': True,
            'lastRAGSyncDate': int(time.time() * 1000)
        })
    except Exception as e:
        print(f"  ⚠️ Could not update note {note_id} (deleted or missing): {e}")
        return 0

    vault_count = sum(1 for u in truly_new if u.get('type') == 'vault')
    news_count = sum(1 for u in truly_new if u.get('type') == 'news')
    print(f"  ✅ [{title}] +{len(truly_new)} new (Vault:{vault_count} News:{news_count}) | Total: {len(merged)}")
    return len(truly_new)

async def main():
    print("=" * 60)
    print("  FULL RAG PIPELINE — Terminal Run")
    print("=" * 60)
    t_start = time.time()

    # Load all notes
    docs = list(db.collection('cloud_notes').stream())
    raw_docs = [{**d.to_dict(), 'id': d.id} for d in docs]

    # Matching pool = user's raw uploaded notes (isStaged == True)
    valid_raw_ids = set(
        d['id'] for d in raw_docs
        if d.get('id') and d.get('isStaged') is True
        and not str(d.get('title', '')).lower().startswith('[extracted]')
        and not str(d.get('title', '')).lower().startswith('[extracting]')
    )

    # Process ONLY Notes Tracker notes that DO NOT ALREADY HAVE updates (skip notes with 'See Updates')
    tracker_notes = [
        d for d in raw_docs 
        if not d.get('isStaged') 
        and not d.get('disableUpdates') 
        and not d.get('hasUpdates') 
        and len(d.get('updatesList', [])) == 0
    ]

    print(f"Raw upload matching pool: {len(valid_raw_ids)}")
    print(f"Notes Tracker notes to process: {len(tracker_notes)}")

    affairs_index = pc.Index('current-affairs')
    vault_index = pc.Index('cloud-vault')

    # Process in concurrent batches of 20
    BATCH = 20
    total_new = 0
    processed = 0

    for i in range(0, len(tracker_notes), BATCH):
        batch = tracker_notes[i:i+BATCH]
        batch_num = i // BATCH + 1
        total_batches = (len(tracker_notes) + BATCH - 1) // BATCH
        print(f"\n--- Batch {batch_num}/{total_batches} ({len(batch)} notes) ---")
        results = await asyncio.gather(*[process_note(n, valid_raw_ids, affairs_index, vault_index) for n in batch])
        batch_new = sum(r for r in results)
        total_new += batch_new
        processed += len(batch)
        elapsed = round(time.time() - t_start, 1)
        print(f"  Batch done | Total processed: {processed}/{len(tracker_notes)} | New updates: {total_new} | Elapsed: {elapsed}s")

    elapsed = round(time.time() - t_start, 1)
    print("\n" + "=" * 60)
    print(f"  ✅ PIPELINE COMPLETE!")
    print(f"  Processed: {processed} notes")
    print(f"  New updates written: {total_new}")
    print(f"  Time taken: {elapsed}s ({round(elapsed/60, 1)} min)")
    print("=" * 60)

asyncio.run(main())
