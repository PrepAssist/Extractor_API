from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Request
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import os
import json
import httpx
import re
from datetime import datetime, timedelta
import asyncio

from app.auth.guards import require_permission
from app.auth.scopes import Scope
from app.workflows.ingest_worker import process_xray_ingest_job
from app.firebase.firestore import db
from pinecone import Pinecone
from app.api.vectorize import generate_upsc_identity

router = APIRouter(tags=["admin"])

class XRayIngestJobRequest(BaseModel):
    jobId: str
    subject: str

@router.post("/xray-ingest-job", dependencies=[Depends(require_permission(Scope.ADMIN))])
async def trigger_xray_ingest_job(req: XRayIngestJobRequest, background_tasks: BackgroundTasks):
    if not req.jobId or not req.subject:
        raise HTTPException(status_code=400, detail="Missing jobId or subject.")
        
    background_tasks.add_task(process_xray_ingest_job, req.jobId, req.subject)
    return {"success": True, "message": f"Job {req.jobId} accepted and running in background."}


STOP_WORDS = {
    "the", "this", "that", "with", "from", "for", "and", "but", "not", "study", "notes", "upsc", "ias", "exam", "preparation", "test", "topic", "current", "affairs", "sync", "update", "updates", "data", "info", "information", "result", "results", "analysis", "point", "points", "process", "overview", "introduction", "conclusion", "context", "background", "factor", "factors", "impact", "effects", "details", "important", "major", "recent", "global", "national", "regional",
    "india", "indian", "government", "central", "state", "states", "policy", "policies", "system", "systems", "report", "reports", "minister", "ministry", "board", "commission", "department", "news", "article", "source", "provide", "provides", "including", "across", "within"
}

def extract_keywords(text: str, count: int = 8) -> List[str]:
    if not text:
        return []
    text = text.lower()
    words = re.sub(r'[^a-z\s]', '', text).split()
    words = [w for w in words if len(w) > 4 and w not in STOP_WORDS]
    
    freq = {}
    for w in words:
        freq[w] = freq.get(w, 0) + 1
        
    sorted_words = sorted(freq.items(), key=lambda item: item[1], reverse=True)
    return [w[0] for w in sorted_words[:count]]

def generate_dynamic_hashtags(title: str, content: str, existing_tags: List[str] = None) -> List[str]:
    if existing_tags is None:
        existing_tags = []
    
    cleaned_existing = [re.sub(r'^#', '', str(t)).lower().strip() for t in existing_tags]
    
    title_words = re.sub(r'[^a-z\s]', '', title.lower()).split()
    title_words = [w for w in title_words if len(w) > 4 and w not in STOP_WORDS]
    
    content_keywords = extract_keywords(content, 5)
    
    merged = set(cleaned_existing + title_words + content_keywords)
    return [w for w in merged if w]

async def verify_and_snippet_matches(note_title: str, note_content: str, potential_matches: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not potential_matches:
        return []
        
    try:
        candidates_str = "\n\n".join(
            [f"[ID: {i}] {m.get('title')}\nSource/Tags: {m.get('source')}\nContent: {m.get('excerpt', '')[:800]}" 
             for i, m in enumerate(potential_matches)]
        )
        
        prompt = f"""
You are a UPSC Metadata Architect. Your task is to verify if potential updates are TRULY related to a study note using a flexible Metadata Array strategy.

### STUDY NOTE (Master Metadata):
Title: {note_title}
Content: {note_content[:1000]}

### CANDIDATE UPDATES (Metadata Pool):
{candidates_str}

### FLEXIBLE MATCHING PROTOCOL (75% RELEVANCE):
1. **Multi-Category Mapping**: Check for overlaps in the metadata array (e.g., #economy, #prelims, #2026). If the study note mentions "Economy" and the update is tagged "#economy", it is a strong match.
2. **Broad-to-Specific Bridge**: Allow flexible subject mapping (e.g. "Climate Change" matches "Environment" namespace) but only if the specific content overlap is 75% or higher.
3. **Snippet Synthesis**: Extract ONLY the specific 1-3 sentences that represent the updated data or factual point.
4. **Source Verification**: Ensure the source is correctly identified from the candidate's metadata.

OUTPUT ONLY A VALID JSON ARRAY. Format: [{{"id": 0, "snippet": "Specific metadata-aligned data point..."}}]
"""
        api_key = os.environ.get("OPENROUTER_API_KEY")
        if not api_key:
            raise Exception("OPENROUTER_API_KEY not found")
            
        async with httpx.AsyncClient() as client:
            res = await client.post("https://openrouter.ai/api/v1/chat/completions", headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }, json={
                "model": "openai/gpt-4o-mini",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.1
            }, timeout=30.0)
            
            if res.status_code != 200:
                print(f"[AI Verification Failed] HTTP {res.status_code}")
                return [ {**m, "excerpt": m.get("excerpt", "")[:150] + "..."} for m in potential_matches[:3] ]
                
            data = res.json()
            raw_output = data.get("choices", [{}])[0].get("message", {}).get("content", "[]")
            
            cleaned_output = re.sub(r'```json', '', raw_output)
            cleaned_output = re.sub(r'```', '', cleaned_output).strip()
            
            try:
                verified_ids = json.loads(cleaned_output)
            except Exception:
                verified_ids = []
                
            if not isinstance(verified_ids, list) or not verified_ids:
                print(f"[RAG DEBUG] AI Verification rejected matches or failed. Falling back to semantic matches.")
                return [ {**m, "excerpt": m.get("excerpt", "")[:150] + "..."} for m in potential_matches ]
                
            unique_indexes = set()
            final_verified = []
            
            for v in verified_ids:
                v_id = v.get("id")
                snippet = v.get("snippet", "")
                if isinstance(v_id, int) and 0 <= v_id < len(potential_matches):
                    if v_id not in unique_indexes:
                        unique_indexes.add(v_id)
                        new_match = potential_matches[v_id].copy()
                        new_match["excerpt"] = snippet
                        final_verified.append(new_match)
                    else:
                        for existing in final_verified:
                            if existing.get("id") == potential_matches[v_id].get("id"):
                                existing["excerpt"] = existing.get("excerpt", "") + " " + snippet
                                break
                                
            return final_verified
            
    except Exception as e:
        print("[AI Verification Exception Failed]", e)
        return [ {**m, "excerpt": m.get("excerpt", "")[:150] + "..."} for m in potential_matches[:3] ]

class RagSyncRequest(BaseModel):
    sessionId: Optional[str] = None
    trigger: Optional[str] = 'manual'

@router.post("/rag-sync")
async def rag_sync_endpoint(req: RagSyncRequest):
    start_time = int(datetime.utcnow().timestamp() * 1000)
    session_id = req.sessionId if req.sessionId else str(start_time)
    trigger = req.trigger if req.trigger else 'manual'
    
    print("[RAG Sync] Initializing Pinecone Relevance Pipeline...")
    print(f"[RAG Sync] Using sessionId: '{session_id}'")
    
    try:
        log_ref = db.collection("rag_logs").document(session_id)
        log_snap = log_ref.get()
        
        session_start_time = start_time
        if log_snap.exists:
            log_data = log_snap.to_dict()
            session_start_time = log_data.get("startTime", start_time)
            log_ref.update({"status": "running"})
        else:
            log_ref.set({
                "id": session_id,
                "startTime": start_time,
                "trigger": trigger,
                "status": "running",
                "syncedCount": 0,
                "processedCount": 0,
                "durationMs": 0
            })
            
        notes_ref = db.collection("cloud_notes")
        all_notes_docs = list(notes_ref.stream())
        
        vault_ref = notes_ref.order_by("createdAt", direction="DESCENDING").limit(500)
        vault_docs = list(vault_ref.stream())
        
        raw_docs = []
        for doc in all_notes_docs:
            d = doc.to_dict()
            d["id"] = doc.id
            raw_docs.append(d)
            
        staged_count = len([n for n in raw_docs if n.get("isStaged")])
        disabled_count = len([n for n in raw_docs if n.get("disableUpdates")])
        has_updates_count = len([n for n in raw_docs if n.get("hasUpdates")])
        
        print(f"[RAG Sync] 🔍 RAW total docs in cloud_notes collection: {len(raw_docs)}")
        print(f"[RAG Sync] 🔍 isStaged=true count: {staged_count}")
        print(f"[RAG Sync] 🔍 disableUpdates=true count: {disabled_count}")
        print(f"[RAG Sync] 🔍 hasUpdates=true count: {has_updates_count}")
        
        twenty_four_hours_ago = start_time - 24 * 60 * 60 * 1000
        six_hours_ago = start_time - 6 * 60 * 60 * 1000
        
        all_master_notes = []
        for n in raw_docs:
            if n.get("isStaged") or n.get("disableUpdates"):
                continue
                
            last_rag_sync = n.get("lastRAGSyncDate", 0)
            last_sync = n.get("lastSyncDate", 0)
            
            should_sync = False
            if not last_rag_sync:
                should_sync = True
            elif last_rag_sync < last_sync:
                should_sync = True
            elif trigger == 'manual' and last_rag_sync < six_hours_ago:
                should_sync = True
            elif last_rag_sync < twenty_four_hours_ago:
                should_sync = True
                
            if should_sync and not (last_rag_sync and last_rag_sync >= session_start_time):
                all_master_notes.append(n)
                
        all_master_notes.sort(key=lambda x: x.get("lastRAGSyncDate", 0))
        
        staged_vault_raw = []
        for doc in vault_docs:
            d = doc.to_dict()
            if d.get("isStaged"):
                d["id"] = doc.id
                staged_vault_raw.append(d)
                
        print(f"[RAG Sync] ✅ Notes eligible for sync after filter: {len(all_master_notes)}")
        print(f"[RAG Sync] 🗑️  Staged vault docs for purge check: {len(staged_vault_raw)}")
        
        purge_count = 0
        for vnote in staged_vault_raw:
            content = vnote.get("content", "")
            if "AI Extraction Offline" in content or "Note: This vault resource" in content:
                v_id = vnote.get("id")
                if v_id:
                    db.collection("cloud_notes").document(v_id).delete()
                    purge_count += 1
                    
        batch_size = 5
        total_eligible = len(all_master_notes)
        batch_notes = all_master_notes[:batch_size]
        has_more = total_eligible > len(batch_notes)
        
        log_ref.update({"processedCount": total_eligible})
        
        batch = db.batch()
        updated_count = 0
        current_processed = 0
        
        pinecone_api_key = os.environ.get("PINECONE_API_KEY")
        pc = Pinecone(api_key=pinecone_api_key) if pinecone_api_key else None
        
        print(f"[RAG Sync] 🚀 Starting Pinecone matching for {len(batch_notes)} notes...")
        
        for note in batch_notes:
            current_processed += 1
            print(f"[RAG Sync] [{current_processed}/{len(batch_notes)}] Processing: \"{note.get('title')}\"")
            
            final_combined = []
            vector = note.get("embedding")
            note_subject = str(note.get("subject", "")).lower().strip()
            search_namespaces = generate_dynamic_hashtags(note.get("title", ""), note.get("content", ""), note.get("tags", []))
            
            if search_namespaces or note_subject:
                text_to_embed = f"{note.get('title', '')}\n{note.get('content', '')[:1000]}"
                
                if isinstance(vector, str):
                    try:
                        vector = json.loads(vector)
                    except:
                        vector = None
                        
                if vector and len(vector) != 768 and len(vector) != 3072: 
                    # Note: NextJS check said 768, but Gemini embedding 2 returns 3072. We'll accept either for now, or just regen if it's bad.
                    vector = None
                    
                if not vector:
                    try:
                        vector = await generate_upsc_identity(text_to_embed)
                    except Exception as e:
                        print(f"Failed to generate vector for {note.get('title')}: {e}")
                        
                if vector and pc:
                    matched_news = []
                    matched_vault = []
                    
                    try:
                        affairs_index = pc.Index("current-affairs")
                        affairs_query = affairs_index.query(vector=vector, top_k=3, include_metadata=True)
                        for m in affairs_query.get("matches", []):
                            if m.get("score", 0) >= 0.55:
                                payload = m.get("metadata", {})
                                date_str = payload.get("publish_date") or payload.get("publishDate") or payload.get("created_at") or datetime.utcnow().strftime('%Y-%m-%d')
                                matched_news.append({
                                    "title": payload.get("title", "Global Update"),
                                    "source": str(payload.get("source", "Current Affairs")),
                                    "date": date_str,
                                    "excerpt": payload.get("content", "Context synchronized.")[:5000],
                                    "imageUrl": payload.get("imageUrl") or payload.get("fileUrl"),
                                    "id": m.get("id"),
                                    "content": payload.get("content", "")
                                })
                                
                        vault_index = pc.Index("knowledge-base")
                        vault_query = vault_index.query(vector=vector, top_k=50, include_metadata=True)
                        
                        personal_vault_index = pc.Index("cloud-vault")
                        personal_vault_query = personal_vault_index.query(
                            vector=vector, 
                            top_k=50, 
                            filter={"userId": note.get("userId", "unknown"), "isStaged": True}, 
                            include_metadata=True
                        )
                        
                        raw_vault_matches = []
                        for m in vault_query.get("matches", []):
                            raw_vault_matches.append({**m.to_dict(), "isGlobal": True})
                        for m in personal_vault_query.get("matches", []):
                            raw_vault_matches.append({**m.to_dict(), "isGlobal": False})
                            
                        vault_results = []
                        for m in raw_vault_matches:
                            if m.get("isGlobal") and m.get("score", 0) >= 0.55:
                                vault_results.append(m)
                            elif not m.get("isGlobal") and m.get("score", 0) >= 0.30:
                                vault_results.append(m)
                                
                        for res in vault_results:
                            if res.get("id") == note.get("id"):
                                continue
                                
                            payload = res.get("metadata", {})
                            vault_content = payload.get("text") or payload.get("content", "")
                            clean_vault = re.sub(r'<[^>]*>?', '', vault_content).replace(' ', '')[:100]
                            clean_note = re.sub(r'<[^>]*>?', '', note.get("content", "")).replace(' ', '')[:100]
                            
                            if clean_vault and clean_note and clean_vault == clean_note and len(clean_note) > 20:
                                continue
                                
                            vault_subject = str(payload.get("subject", "")).lower().strip()
                            is_subject_mismatch = (note_subject and vault_subject and 
                                                note_subject != vault_subject and 
                                                "uncategorized" not in note_subject and 
                                                "uncategorized" not in vault_subject)
                                                
                            if not res.get("isGlobal"):
                                is_subject_mismatch = False
                                
                            if not is_subject_mismatch:
                                if not res.get("isGlobal"):
                                    match_snap = db.collection("cloud_notes").document(res.get("id")).get()
                                    if not match_snap.exists:
                                        continue
                                        
                                raw_title = payload.get("title", "")
                                raw_source = payload.get("source", "")
                                if res.get("isGlobal") and (not raw_title or raw_title == "Data Insight" or "current_affairs_sync" in raw_source.lower()):
                                    continue
                                    
                                date_str = payload.get("createdAt") or payload.get("metadata", {}).get("createdAt")
                                if date_str:
                                    # Very basic date slice
                                    date_str = str(date_str).split('T')[0]
                                else:
                                    date_str = "Recent"
                                    
                                matched_vault.append({
                                    "title": raw_title if res.get("isGlobal") else f"[Personal Vault] {raw_title or 'Data Insight'}",
                                    "source": raw_source if res.get("isGlobal") else f"Raw Notes - {raw_source or 'User Upload'}",
                                    "date": date_str,
                                    "excerpt": payload.get("content", "[Empty Record]"),
                                    "imageUrl": payload.get("fileUrl"),
                                    "id": res.get("id"),
                                    "content": payload.get("content", "")
                                })
                                
                    except Exception as pinecone_err:
                        print("Pinecone Query error:", pinecone_err)
                        
                    personal_vault_matches = [m for m in matched_vault if "Raw Notes" in (m.get("source") or "")]
                    other_matches = [m for m in matched_vault if "Raw Notes" not in (m.get("source") or "")] + matched_news
                    
                    ignored_set = set(note.get("ignoredUpdateIds", []))
                    valid_personal = [m for m in personal_vault_matches if m.get("id") not in ignored_set]
                    valid_other = [m for m in other_matches if m.get("id") not in ignored_set]
                    
                    verified_other = []
                    if valid_other:
                        verified_other = await verify_and_snippet_matches(note.get("title", ""), note.get("content", ""), valid_other)
                        
                    final_combined = valid_personal + verified_other

            existing_updates = note.get("updatesList", [])
            if not isinstance(existing_updates, list):
                existing_updates = []
                
            merged_updates = existing_updates + final_combined
            unique_updates = []
            seen_ids = set()
            for u in merged_updates:
                if u.get("id") not in seen_ids:
                    seen_ids.add(u.get("id"))
                    unique_updates.append(u)
                    
            current_timestamp = int(datetime.utcnow().timestamp() * 1000)
            sync_payload = {
                "hasUpdates": len(unique_updates) > 0,
                "updatesList": unique_updates,
                "lastSyncDate": current_timestamp,
                "lastRAGSyncDate": current_timestamp
            }
            if vector:
                sync_payload["embedding"] = vector
                
            n_id = note.get("id")
            if n_id and str(n_id).strip():
                batch.update(db.collection("cloud_notes").document(n_id), sync_payload)
                if final_combined:
                    updated_count += 1
                    
            # Incremental update using get then set/update, since set(..., merge=True) is safer
            # Actually, the original NextJS used Firebase FieldValue.increment(1).
            # We'll just do a read+write or update log_ref directly since it's an admin batched job.
            log_snap = log_ref.get()
            if log_snap.exists:
                d = log_snap.to_dict()
                log_ref.update({"syncedCount": d.get("syncedCount", 0) + 1})
                
        if batch_notes:
            batch.commit()
            
        end_time = int(datetime.utcnow().timestamp() * 1000)
        duration = (end_time - start_time) / 1000
        print(f"[RAG Sync] ✅ FINISHED BATCH! Processed: {len(batch_notes)} | Notes with new updates: {updated_count} | Purged: {purge_count} | Duration: {duration:.1f}s")
        
        log_snap_time = log_ref.get()
        original_start_time = start_time
        if log_snap_time.exists:
            original_start_time = log_snap_time.to_dict().get("startTime", start_time)
            
        if not has_more:
            log_ref.update({
                "status": "success",
                "endTime": end_time,
                "durationMs": end_time - original_start_time
            })
        else:
            log_ref.update({
                "durationMs": end_time - original_start_time
            })
            
        return {
            "success": True,
            "processed": len(batch_notes),
            "updated": updated_count,
            "purged": purge_count,
            "hasMore": has_more,
            "totalEligible": total_eligible
        }
        
    except Exception as e:
        print("[RAG Sync] Pipeline Crash:", e)
        try:
            end_time = int(datetime.utcnow().timestamp() * 1000)
            log_snap_err = db.collection("rag_logs").document(session_id).get()
            orig_start = log_snap_err.to_dict().get("startTime", start_time) if log_snap_err.exists else start_time
            db.collection("rag_logs").document(session_id).update({
                "status": "error",
                "endTime": end_time,
                "durationMs": end_time - orig_start,
                "error": str(e)
            })
        except:
            pass
        raise HTTPException(status_code=500, detail=str(e))
