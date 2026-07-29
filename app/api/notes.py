import time
from fastapi import APIRouter, HTTPException, Depends, BackgroundTasks
from typing import List, Optional, Dict, Any
from pydantic import BaseModel
from datetime import datetime
import uuid
import json
import asyncio

from app.firebase.firestore import db
from firebase_admin import firestore
from app.auth.dependencies import get_current_user
from app.api.vectorize import process_vectorize_note

router = APIRouter(prefix="/notes", tags=["Notes"])

@firestore.transactional
def enforce_and_reserve_storage(transaction, user_ref, file_size: int):
    snapshot = user_ref.get(transaction=transaction)
    if not snapshot.exists:
        return True # Default allow if profile not found
    
    data = snapshot.to_dict()
    is_unlimited = data.get("isUnlimitedStorage", False)
    if is_unlimited:
        return True
        
    used = data.get("storageUsedBytes", 0)
    limit = data.get("storageLimitBytes", 5 * 1024 * 1024 * 1024)
    
    # Text and Markdown study notes under 2MB are always allowed to save
    if file_size <= 2 * 1024 * 1024:
        transaction.update(user_ref, {
            "storageUsedBytes": used + file_size
        })
        return True

    if (used + file_size) > limit:
        raise Exception("Storage Limit Exceeded")
        
    transaction.update(user_ref, {
        "storageUsedBytes": used + file_size
    })
    return True

@firestore.transactional
def decrement_storage(transaction, user_ref, file_size: int):
    snapshot = user_ref.get(transaction=transaction)
    if not snapshot.exists:
        return True
        
    data = snapshot.to_dict()
    used = data.get("storageUsedBytes", 0)
    new_used = max(0, used - file_size)
    
    transaction.update(user_ref, {
        "storageUsedBytes": new_used
    })
    return True

def verify_db_initialized():
    if db is None:
        raise HTTPException(
            status_code=500,
            detail="Firestore database client is not initialized. Please configure FIREBASE_SERVICE_ACCOUNT_JSON on Render or check credentials."
        )

# Pydantic Models
class UpdatePayload(BaseModel):
    title: str
    source: str
    date: str
    excerpt: str
    imageUrl: Optional[str] = None
    id: str
    content: Optional[str] = None

class MergedSource(BaseModel):
    title: str
    source: str
    date: str
    excerpt: Optional[str] = None
    content: Optional[str] = None
    imageUrl: Optional[str] = None

class CloudNoteBase(BaseModel):
    id: Optional[str] = None
    userId: str
    title: str
    subject: str
    categoryType: str
    type: str
    content: str
    fileUrl: Optional[str] = None
    sourceUrl: Optional[str] = None
    tags: Optional[List[str]] = []
    hasUpdates: Optional[bool] = False
    updatesList: Optional[List[UpdatePayload]] = []
    fileSizeBytes: Optional[int] = None
    createdAt: Optional[int] = None
    disableUpdates: Optional[bool] = False
    ignoredUpdateIds: Optional[List[str]] = []
    isStarred: Optional[bool] = False
    lastSyncDate: Optional[int] = None
    lastRAGSyncDate: Optional[int] = None
    isStaged: Optional[bool] = False
    mergedSources: Optional[List[MergedSource]] = []
    isExtracting: Optional[bool] = False
    jobId: Optional[str] = None
    size: Optional[int] = None

    class Config:
        extra = "ignore"

class CheckUpdatesRequest(BaseModel):
    tags: List[str]
    currentNoteId: Optional[str] = None
    currentContent: Optional[str] = None
    ignoredUpdateIds: Optional[List[str]] = []

def run_check_topic_updates(tags: List[str], currentNoteId: str = None, currentContent: str = None, ignoredUpdateIds: List[str] = None) -> List[dict]:
    verify_db_initialized()
    if not tags:
        return []
        
    ignoredUpdateIds = ignoredUpdateIds or []
    
    # Normalize tags
    lower_tags = [t.lstrip('#').lower().strip() for t in tags if t.strip()]
    if not lower_tags:
        return []
    
    if len(lower_tags) > 10:
        lower_tags = lower_tags[:10]

    # Query Firestore
    affairs_ref = db.collection('current_affairs')
    notes_ref = db.collection('cloud_notes')
    
    # In Firestore python SDK, array_contains_any takes a list
    affairs_query = affairs_ref.where("tags", "array_contains_any", lower_tags).stream()
    notes_query = notes_ref.where("tags", "array_contains_any", lower_tags).stream()
    
    updates = []
    MATCH_THRESHOLD = 0.50
    
    for doc in affairs_query:
        if doc.id in ignoredUpdateIds:
            continue
        data = doc.to_dict()
        
        doc_tags = [t.lstrip('#').lower().strip() for t in data.get('tags', []) if t.strip()]
        
        match_count = sum(1 for tag in lower_tags if tag in doc_tags)
        match_percentage = match_count / len(lower_tags)
        
        if match_percentage >= MATCH_THRESHOLD:
            updates.append({
                "title": data.get('title') or "Target Synchronization Node",
                "source": data.get('source') or data.get('sourceType') or "Daily Global DB",
                "date": data.get('publishDate') or data.get('publishedDate') or datetime.utcnow().strftime('%Y-%m-%d'),
                "excerpt": data.get('content', '')[:300] + "..." if data.get('content') else "Additional synchronization parameters mapped securely.",
                "imageUrl": data.get('imageUrl') or data.get('fileUrl'),
                "id": doc.id
            })

    for doc in notes_query:
        if doc.id in ignoredUpdateIds:
            continue
        data = doc.to_dict()
        
        if data.get('isStaged') is True:
            doc_tags = [t.lstrip('#').lower().strip() for t in data.get('tags', []) if t.strip()]
            
            match_count = sum(1 for tag in lower_tags if tag in doc_tags)
            match_percentage = match_count / len(lower_tags)
            
            # Identical content check
            is_identical_content = False
            if currentContent and data.get('content'):
                # Basic cleanup
                clean_current = currentContent.replace('\n', '').replace(' ', '')[:100]
                clean_doc = data.get('content').replace('\n', '').replace(' ', '')[:100]
                if clean_current == clean_doc and len(clean_current) > 20:
                    is_identical_content = True
            
            if match_percentage >= MATCH_THRESHOLD and doc.id != currentNoteId and not is_identical_content:
                created_at = data.get('createdAt')
                if created_at:
                    # Handle both epoch ms and seconds (just basic heuristic for date)
                    if created_at > 9999999999: # ms
                        date_str = datetime.utcfromtimestamp(created_at/1000).strftime('%Y-%m-%d')
                    else:
                        date_str = datetime.utcfromtimestamp(created_at).strftime('%Y-%m-%d')
                else:
                    date_str = datetime.utcnow().strftime('%Y-%m-%d')

                updates.append({
                    "title": data.get('title') or "Raw Note",
                    "source": f"Raw Notes - {data.get('source') or data.get('title') or 'User Upload'}",
                    "date": date_str,
                    "excerpt": data.get('content', '')[:300] + "..." if data.get('content') else "Mapping new database matrix intelligence.",
                    "imageUrl": data.get('fileUrl') or data.get('imageUrl'),
                    "id": doc.id
                })

    return updates[:50]


@router.get("/")
async def get_notes(user_id: str, is_staged: Optional[bool] = None):
    verify_db_initialized()
    try:
        def _fetch():
            query = db.collection("cloud_notes").where("userId", "==", user_id)
            if is_staged is not None:
                query = query.where("isStaged", "==", is_staged)
            docs = query.stream()
            notes = []
            for doc in docs:
                note_data = doc.to_dict()
                note_data['id'] = doc.id
                notes.append(note_data)
            notes.sort(key=lambda x: x.get('createdAt', 0), reverse=True)
            return notes

        return await asyncio.to_thread(_fetch)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/")
async def save_note(note: CloudNoteBase, background_tasks: BackgroundTasks):
    verify_db_initialized()
    try:
        note_id = note.id or f"local_{uuid.uuid4().hex}"
        
        # Enforce Storage Limits via Transaction
        try:
            file_size = note.fileSizeBytes or 102400 # Default 100KB for text notes
            user_ref = db.collection("users").document(note.userId)
            transaction = db.transaction()
            await asyncio.to_thread(enforce_and_reserve_storage, transaction, user_ref, file_size)
        except Exception as te:
            if "Storage Limit Exceeded" in str(te):
                raise HTTPException(status_code=403, detail="Storage Limit Exceeded")
            else:
                print(f"[Storage Check Warning] {te}")
                
        normalized_tags = [t.lstrip('#').lower().strip() for t in (note.tags or []) if t.strip()]
        
        active_updates = []
        if normalized_tags and not note.disableUpdates:
            active_updates = await asyncio.to_thread(
                run_check_topic_updates,
                normalized_tags,
                note_id,
                note.content,
                note.ignoredUpdateIds or []
            )

        current_time = int(time.time() * 1000)
        
        final_note = note.dict(exclude_none=True)

        # Firestore hard limit is 1MB per document.
        # Truncate content to 900KB to ensure it always fits.
        MAX_CONTENT_BYTES = 900_000
        content_bytes = final_note.get("content", "").encode("utf-8")
        if len(content_bytes) > MAX_CONTENT_BYTES:
            final_note["content"] = content_bytes[:MAX_CONTENT_BYTES].decode("utf-8", errors="ignore")
            print(f"[Note {note_id}] Content truncated from {len(content_bytes)} to {MAX_CONTENT_BYTES} bytes for Firestore.")

        final_note.update({
            'id': note_id,
            'updatesList': active_updates,
            'hasUpdates': len(active_updates) > 0,
            'tags': normalized_tags,
            'isStaged': note.isStaged if note.isStaged is not None else False,
            'lastSyncDate': note.lastSyncDate or (current_time if len(active_updates) > 0 else None),
            'lastRAGSyncDate': note.lastRAGSyncDate or (current_time if len(active_updates) > 0 else None),
            'createdAt': note.createdAt or current_time,
            'isVerified': False
        })
        
        # Remove any lingering None values cleanly
        final_note = {k: v for k, v in final_note.items() if v is not None}
        
        await asyncio.to_thread(lambda: db.collection("cloud_notes").document(note_id).set(final_note))
        
        # Trigger background Pinecone vectorization task
        background_tasks.add_task(process_vectorize_note, note_id)
        
        return {"id": note_id, "updates": active_updates}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.put("/{note_id}")
async def update_note(note_id: str, note_update: dict):
    verify_db_initialized()
    try:
        def _update():
            doc_ref = db.collection("cloud_notes").document(note_id)
            if not doc_ref.get().exists:
                raise Exception("Note not found")
            doc_ref.update(note_update)
        await asyncio.to_thread(_update)
        return {"success": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.delete("/{note_id}")
async def delete_note(note_id: str):
    verify_db_initialized()
    try:
        def _delete():
            doc_ref = db.collection("cloud_notes").document(note_id)
            doc_snap = doc_ref.get()
            if doc_snap.exists:
                data = doc_snap.to_dict()
                file_size = data.get("fileSizeBytes") or 102400
                user_id = data.get("userId")
                
                # Decrement storage
                if user_id:
                    user_ref = db.collection("users").document(user_id)
                    transaction = db.transaction()
                    decrement_storage(transaction, user_ref, file_size)
                
                # Delete note
                doc_ref.delete()
        await asyncio.to_thread(_delete)
        return {"success": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/check-updates")
async def check_updates(req: CheckUpdatesRequest):
    verify_db_initialized()
    try:
        updates = await asyncio.to_thread(
            run_check_topic_updates,
            req.tags,
            req.currentNoteId,
            req.currentContent,
            req.ignoredUpdateIds
        )
        return {"updates": updates}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

class MergeUpdatesRequest(BaseModel):
    existingContent: str
    updates: List[Dict[str, Any]]

@router.post("/merge-updates")
async def merge_updates(req: MergeUpdatesRequest):
    try:
        import os
        import httpx
        import markdown
        import re

        if not req.existingContent or not req.updates:
            raise HTTPException(status_code=400, detail="Missing required notes or updates array.")

        api_key = os.environ.get("OPENROUTER_API_KEY")
        if not api_key:
            raise Exception("Missing OpenRouter API Key natively.")

        updates_string = "\n\n".join(
            [f"Update {i+1} ({u.get('date', 'Recent')} - {u.get('source', 'News')}): {u.get('title', '')}\n{u.get('excerpt', u.get('content', ''))}" 
             for i, u in enumerate(req.updates)]
        )

        prompt = f"""You are a hyper-intelligent UPSC Civil Services exam mentor specializing exclusively in synthesizing robust conceptual structures.

Your objective is to seamlessly MERGE and SUMMARIZE new global current affairs updates strictly into the user's existing core Notes, explicitly retaining all foundational information securely.

### Existing Core Notes:
{req.existingContent}

### Newly Detected Constraints (Global Updates):
{updates_string}

INSTRUCTIONS:
1. Meticulously synthesize all provided updates (Global News & Vault Data) into the existing notes.
2. If the existing notes have logical sections (e.g., ### Headers), interweave new updates into their corresponding sections based on context.
3. If an update introduces a new dimension, create a professional "### Contemporary Context" or specific sub-header to house it.
4. Prioritize factual density and academic depth; bold key terms and use clean bullet points for readability.
5. Ensure the final document flows as a single, cohesive, and deeply exhaustive study manual.
6. Explicitly retain the student's original foundational information; do not summarize the original notes away.
7. OUTPUT STRICTLY THE RAW MARKDOWN TEXT. NO INTRODUCTIONS, NO CODE BLOCKS, NO CONVERSATIONAL CHATTER. DO NOT add any 'Sources Integrated' or footer section at the end."""

        async with httpx.AsyncClient() as client:
            res = await client.post("https://openrouter.ai/api/v1/chat/completions", headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }, json={
                "model": "openai/gpt-4o-mini",
                "max_tokens": 3500,
                "temperature": 0.3,
                "messages": [{"role": "user", "content": prompt}]
            }, timeout=60.0)

            if res.status_code != 200:
                raise Exception(f"OpenRouter processing API failed gracefully. HTTP {res.status_code}")

            ai_data = res.json()
            merged_markdown = ai_data.get("choices", [{}])[0].get("message", {}).get("content", "")

            # Auto-strip accidental nested markdown wrappings explicitly
            merged_markdown = re.sub(r'^```[a-z]*\s*', '', merged_markdown, flags=re.IGNORECASE)
            merged_markdown = re.sub(r'```$', '', merged_markdown).strip()

            # Convert markdown -> HTML natively so it is always stored as consistent HTML in Firebase
            merged_text_html = markdown.markdown(merged_markdown, extensions=['extra', 'nl2br'])

            return {"mergedText": merged_text_html}

    except Exception as e:
        print("AI Target Merge Pipeline Crash:", e)
        raise HTTPException(status_code=500, detail=str(e))
