from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Request, UploadFile, File
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import os
import json
import httpx
import re
from datetime import datetime, timedelta
import asyncio
import time

from app.auth.guards import require_permission
from app.auth.scopes import Scope
from app.workflows.ingest_worker import process_xray_ingest_job
from app.firebase.firestore import db
from pinecone import Pinecone
from app.api.vectorize import generate_upsc_identity
from app.config import settings
from app.services.embedding_service import EmbeddingService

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
        api_key = os.environ.get("OPENROUTER_API_KEY") or settings.OPENROUTER_API_KEY
        if not api_key:
            print("[RAG Sync Warning] OPENROUTER_API_KEY not found - fallback to semantic matches")
            return [ {**m, "excerpt": m.get("excerpt", "")[:300] + "..."} for m in potential_matches[:5] ]
            
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.post("https://openrouter.ai/api/v1/chat/completions", headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }, json={
                "model": "google/gemini-2.5-flash",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.1
            }, timeout=10.0)
            
            if res.status_code != 200:
                print(f"[AI Verification Failed] HTTP {res.status_code} - fallback to semantic matches")
                return [ {**m, "excerpt": m.get("excerpt", "")[:300] + "..."} for m in potential_matches[:5] ]
                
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
                return [ {**m, "excerpt": m.get("excerpt", "")[:150] + "..."} for m in potential_matches[:5] ]
                
            unique_indexes = set()
            final_verified = []
            
            for v in verified_ids:
                v_id = v.get("id")
                snippet = (v.get("snippet", "") or "").strip()
                if isinstance(v_id, int) and 0 <= v_id < len(potential_matches):
                    if not snippet:
                        snippet = potential_matches[v_id].get("excerpt", "")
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
        return [ {**m, "excerpt": m.get("excerpt", "")[:150] + "..."} for m in potential_matches[:5] ]

class RagSyncRequest(BaseModel):
    sessionId: Optional[str] = None
    trigger: Optional[str] = 'manual'
    forceReSync: Optional[bool] = False
    batchSize: Optional[int] = None
    targetNoteId: Optional[str] = None

@router.post("/rag-sync")
async def rag_sync_endpoint(req: RagSyncRequest):
    start_time = int(time.time() * 1000)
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
            
        def stream_docs_safe(ref):
            for attempt in range(3):
                try:
                    return list(ref.stream())
                except Exception as stream_err:
                    print(f"[Firestore Stream Warning] Attempt {attempt+1}/3 failed: {stream_err}")
                    time.sleep(0.5 * (attempt + 1))
            try:
                return list(ref.get())
            except Exception as get_err:
                print(f"[Firestore Get Error] {get_err}")
                return []

        notes_ref = db.collection("cloud_notes")
        all_notes_docs = stream_docs_safe(notes_ref)
        
        raw_docs = []
        for doc in all_notes_docs:
            d = doc.to_dict()
            d["id"] = doc.id
            raw_docs.append(d)
            
        staged_count = len([n for n in raw_docs if n.get("isStaged")])
        disabled_count = len([n for n in raw_docs if n.get("disableUpdates")])
        has_updates_count = len([n for n in raw_docs if n.get("hasUpdates")])
        
        # valid_raw_note_ids = the user's raw uploaded PDFs (3-5 files) — used as MATCHING POOL in cloud-vault
        # NOT the notes to run RAG on — those are ALL Notes Tracker notes (non-staged)
        valid_raw_note_ids = set(
            d["id"] for d in raw_docs 
            if d.get("id") and d.get("isStaged") is True and not str(d.get("title", "")).lower().startswith("[extracted]") and not str(d.get("title", "")).lower().startswith("[extracting]")
        )
        
        target_note_id = getattr(req, "targetNoteId", None)
        force_resync = getattr(req, "forceReSync", False) or getattr(req, "force", False) or bool(target_note_id)

        if target_note_id:
            all_master_notes = [d for d in raw_docs if d.get("id") == target_note_id]
        elif force_resync:
            all_master_notes = [
                d for d in raw_docs
                if not d.get("isStaged") 
                and not d.get("disableUpdates") 
                and d.get("lastRAGSyncSessionId") != session_id
            ]
        else:
            # Check for notes needing initial RAG processing (excluding notes that ALREADY have pending updates as per notes-tracker-depth.md spec)
            all_master_notes = [
                d for d in raw_docs
                if not d.get("isStaged") 
                and not d.get("disableUpdates") 
                and not d.get("hasUpdates")
                and len(d.get("updatesList", [])) == 0
                and d.get("lastRAGSyncSessionId") != session_id
            ]

        total_master_count = len([d for d in raw_docs if not d.get("isStaged") and not d.get("disableUpdates")])

        if not all_master_notes:
            end_time = int(time.time() * 1000)
            log_ref.update({
                "status": "success",
                "syncedCount": total_master_count,
                "processedCount": total_master_count,
                "endTime": end_time,
                "durationMs": end_time - start_time
            })
            return {
                "success": True,
                "processed": 0,
                "updated": 0,
                "purged": 0,
                "hasMore": False,
                "totalEligible": 0,
                "message": f"All {total_master_count} Notes Up to Date (0 Pending)"
            }

        all_master_notes.sort(key=lambda x: 0 if str(x.get("id")).startswith("test_tracker") else 1)

        
        purge_count = 0
        if not log_snap.exists:
            vault_ref = notes_ref.order_by("createdAt", direction="DESCENDING").limit(200)
            vault_docs = stream_docs_safe(vault_ref)
            for doc in vault_docs:
                d = doc.to_dict()
                if d.get("isStaged"):
                    content = d.get("content", "")
                    if "AI Extraction Offline" in content or "Note: This vault resource" in content:
                        db.collection("cloud_notes").document(doc.id).delete()
                        purge_count += 1
                        
        batch_size = getattr(req, "batchSize", 5) or 5
        
        # Lock total_eligible to the initial session total so the counter remains fixed (e.g. 14) as batches run
        if log_snap.exists and log_data.get("processedCount", 0) > 0:
            total_eligible = log_data.get("processedCount")
        else:
            total_eligible = len(all_master_notes)

        batch_notes = all_master_notes[:batch_size]
        has_more = len(all_master_notes) > len(batch_notes)
        
        log_ref.update({"processedCount": total_eligible})
        
        batch = db.batch()
        updated_count = 0
        
        pinecone_api_key = os.environ.get("PINECONE_API_KEY") or settings.PINECONE_API_KEY
        pc = Pinecone(api_key=pinecone_api_key) if pinecone_api_key else None
        
        print(f"[RAG Sync] 🚀 Starting Pinecone matching for {len(batch_notes)} notes...")

        raw_docs_map = {d["id"]: d for d in raw_docs if d.get("id")}

        def parse_timestamp_ms(val):
            if not val:
                return 0
            if hasattr(val, "timestamp"):
                return int(val.timestamp() * 1000)
            if isinstance(val, (int, float)):
                return int(val if val > 1e11 else val * 1000)
            if isinstance(val, str):
                s = val.strip()
                if s.isdigit() or (s.replace(".", "", 1).isdigit()):
                    try:
                        num = float(s)
                        return int(num if num > 1e11 else num * 1000)
                    except:
                        pass
                try:
                    return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000)
                except:
                    pass
                try:
                    return int(datetime.strptime(s[:10], "%Y-%m-%d").timestamp() * 1000)
                except:
                    return 0
            return 0

        async def process_single_note(note):
            t_start = time.time()
            final_combined = []
            vector = note.get("embedding")

            # Laya Invariants: Check if note was previously merged or ignored
            is_merged = bool(
                note.get("isMerged") 
                or note.get("lastMergedTimestamp") 
                or (isinstance(note.get("mergedSources"), list) and len(note.get("mergedSources")) > 0)
            )
            last_merged_time = parse_timestamp_ms(note.get("lastMergedTimestamp", 0))
            last_ignored_time = parse_timestamp_ms(note.get("lastIgnoredTimestamp", 0))
            cutoff_time = max(last_ignored_time, last_merged_time)

            ignored_set = set(note.get("ignoredUpdateIds", []))
            merged_source_ids = set()
            for s in (note.get("mergedSources") or []):
                if isinstance(s, dict) and s.get("id"):
                    merged_source_ids.add(str(s.get("id")))
            note_subject = str(note.get("subject", "")).lower().strip()
            search_namespaces = generate_dynamic_hashtags(note.get("title", ""), note.get("content", ""), note.get("tags", []))
            
            if search_namespaces or note_subject:
                text_to_embed = f"{note.get('title', '')}\n{note.get('content', '')[:1000]}"
                
                if isinstance(vector, str):
                    try:
                        vector = json.loads(vector)
                    except:
                        vector = None
                        
                if vector and len(vector) != 3072: 
                    vector = None
                    
                if not vector:
                    try:
                        embedder = EmbeddingService()
                        vector = embedder.embed(text_to_embed, dimensionality=3072)
                        if vector and any(v != 0 for v in vector):
                            db.collection("cloud_notes").document(note.get("id")).update({
                                "embedding": json.dumps(vector)
                            })
                    except Exception as embed_err:
                        print(f"  ⚠️ Could not generate embedding for note [{note.get('title', '')[:25]}]: {embed_err}")
                        vector = None
                        
                if vector and pc:
                    matched_news = []
                    matched_vault = []
                    
                    t_pine = time.time()
                    try:
                        # 1. Global news from current-affairs index
                        affairs_index = pc.Index("current-affairs")
                        affairs_query = await asyncio.to_thread(affairs_index.query, vector=vector, top_k=5, include_metadata=True)
                        for m in affairs_query.get("matches", []):
                            if m.get("score", 0) >= 0.25:
                                doc_id = m.get("id")
                                if not doc_id or doc_id in ignored_set or doc_id in merged_source_ids:
                                    continue
                                payload = m.get("metadata", {})
                                
                                cf_doc = db.collection("current_affairs").document(doc_id).get() if doc_id else None
                                cf_data = cf_doc.to_dict() if (cf_doc and cf_doc.exists) else {}
                                
                                real_title = cf_data.get("title") or payload.get("title") or "Global Update"
                                real_source = cf_data.get("source") or payload.get("source") or "Current Affairs"
                                real_content = cf_data.get("content") or payload.get("content") or "Context synchronized."
                                date_str = cf_data.get("publishDate") or cf_data.get("publish_date") or payload.get("publish_date") or payload.get("publishDate") or datetime.utcnow().strftime('%Y-%m-%d')
                                
                                if not real_content or real_content.strip() == "...":
                                    continue
                                
                                cf_created = cf_data.get("createdAt")
                                item_ts = parse_timestamp_ms(cf_created) or parse_timestamp_ms(date_str)
                                    
                                matched_news.append({
                                    "title": real_title,
                                    "source": str(real_source),
                                    "date": date_str,
                                    "excerpt": str(real_content)[:500],
                                    "imageUrl": cf_data.get("imageUrl") or payload.get("imageUrl") or payload.get("fileUrl"),
                                    "id": doc_id,
                                    "content": str(real_content),
                                    "type": "news",
                                    "timestamp": item_ts
                                })
                                
                        # 2. Only raw notes uploaded by that specific user from cloud-vault (strictly excluding extracted notes / other users)
                        # INVARIANT: If note is already merged (is_merged == True), NEVER ping or attach Cloud Vault raw notes!
                        # Merged notes receive ONLY new Global News from that date onwards.
                        note_user_id = note.get("userId")
                        if not is_merged and note_user_id and note_user_id != "unknown":
                            personal_vault_index = pc.Index("cloud-vault")
                            personal_vault_query = await asyncio.to_thread(
                                personal_vault_index.query,
                                vector=vector, 
                                top_k=50, 
                                filter={"userId": note_user_id, "isStaged": True}, 
                                include_metadata=True
                            )
                            
                            raw_matches = personal_vault_query.get("matches", [])
                            print(f"  🔍 [{note.get('title','')[:25]}] vault query returned {len(raw_matches)} results | valid_raw_ids={len(valid_raw_note_ids)}")
                            for res in raw_matches[:5]:
                                print(f"     match: id={res.get('id')} score={res.get('score',0):.3f} inValid={res.get('id') in valid_raw_note_ids} title={res.get('metadata',{}).get('title','')[:30]}")

                            vault_matches = personal_vault_query.get("matches", [])
                            adaptive_threshold = 0.30

                            # Step 1: Laya Minimum 3 Raw Notes Guarantee — adaptively relax threshold down to 0.20 if needed
                            while adaptive_threshold >= 0.20:
                                candidate_bases = set()
                                for res in vault_matches:
                                    if res.get("score", 0) >= adaptive_threshold:
                                        raw_id = res.get("id", "")
                                        base_id = raw_id.split("_chunk_")[0]
                                        if base_id == note.get("id") or base_id not in valid_raw_note_ids:
                                            continue
                                        if base_id in ignored_set or base_id in merged_source_ids:
                                            continue
                                        raw_doc = raw_docs_map.get(base_id, {})
                                        payload = res.get("metadata", {})
                                        raw_ts = (
                                            parse_timestamp_ms(raw_doc.get("createdAt"))
                                            or parse_timestamp_ms(raw_doc.get("updatedAt"))
                                            or parse_timestamp_ms(payload.get("createdAt"))
                                            or parse_timestamp_ms(payload.get("timestamp"))
                                        )
                                        if cutoff_time > 0 and (not raw_ts or raw_ts <= cutoff_time):
                                            continue
                                        vault_title = str(payload.get("title", ""))
                                        if "[extracted]" in vault_title.lower() or "[extracting]" in vault_title.lower():
                                            continue
                                        candidate_bases.add(base_id)
                                if len(candidate_bases) >= 3 or adaptive_threshold <= 0.20:
                                    break
                                adaptive_threshold = round(adaptive_threshold - 0.02, 2)

                            # Step 2: Group chunks without duplication
                            grouped_chunks = {}
                            seen_chunk_ids = set()
                            for res in vault_matches:
                                if res.get("score", 0) < adaptive_threshold:
                                    continue
                                raw_id = res.get("id", "")
                                if raw_id in seen_chunk_ids:
                                    continue
                                base_id = raw_id.split("_chunk_")[0]
                                if base_id == note.get("id") or base_id not in valid_raw_note_ids:
                                    continue
                                if base_id in ignored_set or base_id in merged_source_ids:
                                    continue
                                raw_doc = raw_docs_map.get(base_id, {})
                                payload = res.get("metadata", {})
                                raw_ts = (
                                    parse_timestamp_ms(raw_doc.get("createdAt"))
                                    or parse_timestamp_ms(raw_doc.get("updatedAt"))
                                    or parse_timestamp_ms(payload.get("createdAt"))
                                    or parse_timestamp_ms(payload.get("timestamp"))
                                )
                                if cutoff_time > 0 and (not raw_ts or raw_ts <= cutoff_time):
                                    continue
                                vault_title = str(payload.get("title", ""))
                                if "[extracted]" in vault_title.lower() or "[extracting]" in vault_title.lower():
                                    continue
                                seen_chunk_ids.add(raw_id)
                                if base_id not in grouped_chunks:
                                    grouped_chunks[base_id] = []
                                grouped_chunks[base_id].append(res)
                                
                            for base_id, chunks in grouped_chunks.items():
                                chunks.sort(key=lambda x: x.get("metadata", {}).get("chunk_index", 0))
                                
                                merged_content = ""
                                max_score = 0
                                prev_index = -2
                                prev_chapter = None
                                chunk_indices = []
                                payload_ref = chunks[0].get("metadata", {})
                                
                                for chunk in chunks:
                                    score = chunk.get("score", 0)
                                    if score > max_score:
                                        max_score = score
                                        
                                    c_meta = chunk.get("metadata", {})
                                    c_idx = c_meta.get("chunk_index", 0)
                                    chunk_indices.append(c_idx)
                                    
                                    text = c_meta.get("content", "") or c_meta.get("text", "")
                                    curr_chapter = c_meta.get("chapter", "Unknown Section")
                                    
                                    if c_idx == prev_index + 1 and curr_chapter == prev_chapter:
                                        if len(text) > 500:
                                            merged_content += "\n" + text[450:]
                                        else:
                                            merged_content += "\n" + text
                                    else:
                                        if merged_content:
                                            merged_content += "\n\n[...]\n\n"
                                        merged_content += text
                                        
                                    prev_index = c_idx
                                    prev_chapter = curr_chapter
                                    
                                # Re-ranking boost: +0.01 per additional chunk to prioritize comprehensive sections
                                max_score += (len(chunks) - 1) * 0.01
                                
                                # Clean up formatting glitches from raw PDF extraction
                                merged_content = re.sub(r'(?m)^#{1,6}\s*', '', merged_content) # Remove markdown headers like ####
                                merged_content = re.sub(r'(?m)^(\d+\.)\s*\n\s*', r'\1 ', merged_content) # Fix broken list items (e.g. "1.\nText" -> "1. Text")
                                    
                                clean_vault = re.sub(r'<[^>]*>?', '', merged_content).replace(' ', '')[:100]
                                clean_note = re.sub(r'<[^>]*>?', '', note.get("content", "")).replace(' ', '')[:100]
                                if clean_vault and clean_note and clean_vault == clean_note and len(clean_note) > 20:
                                    continue
                                    
                                date_str = payload_ref.get("createdAt")
                                date_str = str(date_str).split('T')[0] if date_str else "Recent"
                                
                                chunk_range_str = f"Chunks {min(chunk_indices)}-{max(chunk_indices)}" if chunk_indices else "Chunk 0"
                                source_val = f"Raw Notes - {payload_ref.get('source') or 'User Upload'} ({chunk_range_str})"
                                
                                matched_vault.append({
                                    "title": f"[Personal Vault] {payload_ref.get('title') or 'Data Insight'}",
                                    "source": source_val,
                                    "date": date_str,
                                    "excerpt": merged_content,
                                    "imageUrl": payload_ref.get("fileUrl"),
                                    "id": base_id,
                                    "content": merged_content,
                                    "type": "vault",
                                    "score": max_score,
                                    "chapter": payload_ref.get("chapter", "Unknown Section"),
                                    "chunkRange": chunk_range_str
                                })
                            
                            matched_vault.sort(key=lambda x: x.get("score", 0), reverse=True)
                            for m in matched_vault:
                                m.pop("score", None)
                                
                        print(f"  ⚡ [{note.get('title')[:20]}] Pinecone queries took {round(time.time() - t_pine, 2)}s")
                    except Exception as pinecone_err:
                        print("Pinecone Query error:", pinecone_err)
                        
                    if is_merged:
                        valid_personal = []
                    else:
                        unignored_vault = [
                            m for m in matched_vault 
                            if m.get("id") not in ignored_set and m.get("id") not in merged_source_ids
                        ]
                        min_raw_count = max(3, min(5, len(unignored_vault)))
                        valid_personal = unignored_vault[:min_raw_count]

                    def is_news_valid(item):
                        item_id = item.get("id")
                        if not item_id or item_id in ignored_set or item_id in merged_source_ids:
                            return False
                        if cutoff_time > 0:
                            ts = item.get("timestamp", 0)
                            if not ts or ts <= cutoff_time:
                                return False
                        return True

                    valid_news = [m for m in matched_news if is_news_valid(m)][:5]
                    
                    verified_news = []
                    if valid_news:
                        t_ai = time.time()
                        verified_news = await verify_and_snippet_matches(note.get("title", ""), note.get("content", ""), valid_news[:5])
                        print(f"  ⚡ [{note.get('title')[:20]}] OpenRouter AI took {round(time.time() - t_ai, 2)}s")
                        
                    final_combined = valid_personal + verified_news

            print(f"  ✨ Note [{note.get('title')[:20]}] TOTAL TIME: {round(time.time() - t_start, 2)}s")
            return note, final_combined, vector

        results = await asyncio.gather(*[process_single_note(n) for n in batch_notes])

        for result in results:
            if result is None:
                continue  # Note was skipped (no stored embedding)
            note, final_combined, vector = result
            existing_updates = note.get("updatesList", [])
            if not isinstance(existing_updates, list):
                existing_updates = []
                
            note_ignored_set = set(note.get("ignoredUpdateIds", []))
            clean_existing = []
            for u in existing_updates:
                u_title = str(u.get("title", "")).lower()
                u_source = str(u.get("source", "")).lower()
                u_type = u.get("type")
                if "[community insight]" in u_title or "[global vault]" in u_title or u_source == "current_affairs_sync" or not u_type:
                    continue
                u_id = str(u.get("id", ""))
                if u_id in note_ignored_set or u_id in merged_source_ids:
                    continue
                if is_merged and (u_type == "vault" or "raw notes" in u_source or "[personal vault]" in u_title):
                    continue
                clean_existing.append(u)

            merged_updates = final_combined + clean_existing
            unique_updates = []
            seen_ids = set()
            for u in merged_updates:
                u_id = u.get("id")
                if u_id and u_id not in seen_ids:
                    seen_ids.add(u_id)
                    unique_updates.append(u)
                    
            def is_raw_note_update(item):
                source = str(item.get("source", "")).lower()
                title = str(item.get("title", "")).lower()
                return item.get("type") == "vault" or "raw notes" in source or "[personal vault]" in title

            raw_updates = [u for u in unique_updates if is_raw_note_update(u)][:5]
            news_updates = [u for u in unique_updates if not is_raw_note_update(u)][:5]
            unique_updates = raw_updates + news_updates

            for u in unique_updates:
                u.pop("timestamp", None)
                    
            current_timestamp = int(time.time() * 1000)
            sync_payload = {
                "hasUpdates": len(unique_updates) > 0,
                "updatesList": unique_updates,
                "lastSyncDate": current_timestamp,
                "lastRAGSyncDate": current_timestamp,
                "lastRAGSyncSessionId": session_id
            }
                
            n_id = note.get("id")
            if n_id and str(n_id).strip():
                batch.update(db.collection("cloud_notes").document(n_id), sync_payload)
                if final_combined:
                    updated_count += 1
                    
        if batch_notes:
            batch.commit()

        log_snap = log_ref.get()
        if log_snap.exists:
            d = log_snap.to_dict()
            current_synced = d.get("syncedCount", 0)
            current_updated = d.get("updatedCount", 0)
            log_ref.update({
                "syncedCount": current_synced + len(batch_notes),
                "updatedCount": current_updated + updated_count,
                "processedCount": total_eligible
            })
            
        end_time = int(time.time() * 1000)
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
                "durationMs": end_time - original_start_time,
                "processedCount": total_eligible
            })
        else:
            log_ref.update({
                "durationMs": end_time - original_start_time,
                "processedCount": total_eligible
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
            end_time = int(time.time() * 1000)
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

class PIBFetchRequest(BaseModel):
    date: str

@router.post("/pib/fetch-list", dependencies=[Depends(require_permission(Scope.ADMIN))])
async def pib_fetch_list(req: PIBFetchRequest):
    if not req.date:
        raise HTTPException(status_code=400, detail="Missing target date string (YYYY-MM-DD)")
        
    parts = req.date.split('-')
    if len(parts) != 3:
        raise HTTPException(status_code=400, detail="Invalid date format. Expected YYYY-MM-DD.")
        
    year, month_str, day_str = parts
    day = str(int(day_str))
    month = str(int(month_str))
    cb = int(time.time() * 1000)
    
    target_url = f"https://www.pib.gov.in/Allrel.aspx?reg=3&lang=1&_cb={cb}"
    print(f"[pib-scraper] GET initial page to retrieve ASP.NET state parameters: {target_url}")
    
    async with httpx.AsyncClient(timeout=30.0) as client:
        get_res = await client.get(target_url, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        })
        
        if get_res.status_code != 200:
            raise HTTPException(status_code=500, detail=f"PIB page GET initial fetch failed: {get_res.status_code}")
            
        html = get_res.text
        cookies = get_res.headers.get('set-cookie')
        
        # Regex helper to extract hidden input values dynamically
        fields = {}
        for m in re.finditer(r'<input\s+[^>]*type=["\']hidden["\'][^>]*name=["\']([^"\']+)["\'][^>]*value=["\']([^"\']*)["\']', html, re.IGNORECASE):
            fields[m.group(1)] = m.group(2)
        for m in re.finditer(r'<input\s+[^>]*name=["\']([^"\']+)["\'][^>]*value=["\']([^"\']*)["\'][^>]*type=["\']hidden["\']', html, re.IGNORECASE):
            fields[m.group(1)] = m.group(2)
        for m in re.finditer(r'<input\s+[^>]*value=["\']([^"\']*)["\'][^>]*name=["\']([^"\']+)["\'][^>]*type=["\']hidden["\']', html, re.IGNORECASE):
            fields[m.group(2)] = m.group(1)
            
        if '__VIEWSTATE' not in fields or '__EVENTVALIDATION' not in fields:
            raise HTTPException(status_code=500, detail="Could not extract __VIEWSTATE or __EVENTVALIDATION from initial response HTML.")
            
        payload = dict(fields)
        payload['ctl00$ContentPlaceHolder1$ddlMinistry'] = '0'
        payload['ctl00$ContentPlaceHolder1$ddlday'] = day
        payload['ctl00$ContentPlaceHolder1$ddlMonth'] = month
        payload['ctl00$ContentPlaceHolder1$ddlYear'] = year
        payload['ctl00$ContentPlaceHolder1$hydregionid'] = '3'
        payload['ctl00$ContentPlaceHolder1$hydLangid'] = '1'
        payload['__EVENTTARGET'] = 'ctl00$ContentPlaceHolder1$ddlday'
        payload['__EVENTARGUMENT'] = ''
        
        req_headers = {
            'Content-Type': 'application/x-www-form-urlencoded',
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Referer': target_url
        }
        if cookies:
            req_headers['Cookie'] = cookies.split(';')[0]
            
        post_res = await client.post(target_url, headers=req_headers, data=payload)
        
        if post_res.status_code != 200:
            raise HTTPException(status_code=500, detail=f"PIB page POST date filter request failed: {post_res.status_code}")
            
        post_html = post_res.text
        if "Page you have requested is not available" in post_html:
            raise HTTPException(status_code=500, detail="PIB server rejected ASP.NET POST inputs (Page not available error).")
            
        releases = []
        seen_prids = set()

        ministry_blocks = re.split(r"<h3\b[^>]*>", post_html, flags=re.IGNORECASE)
        for i in range(1, len(ministry_blocks)):
            block = ministry_blocks[i]
            h3_end_pos = block.find('</h3>')
            if h3_end_pos == -1:
                continue

            ministry_name = re.sub(r'<[^>]*>', '', block[:h3_end_pos])
            ministry_name = re.sub(r'\s+', ' ', ministry_name).strip()
            rest_of_block = block[h3_end_pos + 5:]

            for link_match in re.finditer(r"<a\s+[^>]*href=['\"]/(?:PressReleasePage|PressReleaseDetail)\.aspx\?PRID=(\d+)['\"][^>]*>([\s\S]*?)</a>", rest_of_block, re.IGNORECASE):
                prid = link_match.group(1)
                if prid not in seen_prids:
                    seen_prids.add(prid)
                    title = re.sub(r'<[^>]*>', '', link_match.group(2))
                    title = re.sub(r'\s+', ' ', title).strip()
                    releases.append({
                        "prid": prid,
                        "title": title,
                        "ministry": ministry_name or 'General',
                        "selected": False
                    })

        if len(releases) == 0:
            for link_match in re.finditer(r"<a\s+[^>]*href=['\"][^'\"]*PRID=(\d+)[^'\"]*['\"][^>]*>([\s\S]*?)</a>", post_html, re.IGNORECASE):
                prid = link_match.group(1)
                if prid not in seen_prids:
                    seen_prids.add(prid)
                    title = re.sub(r'<[^>]*>', '', link_match.group(2))
                    title = re.sub(r'\s+', ' ', title).strip()
                    releases.append({
                        "prid": prid,
                        "title": title,
                        "ministry": 'General / PIB Release',
                        "selected": False
                    })
                
        print(f"[pib-scraper] Successfully fetched {len(releases)} releases for {req.date}")
        
        google_api_key = (
            os.environ.get("GEMINI_API_KEY")
            or getattr(settings, "GEMINI_API_KEY", None)
            or os.environ.get("GOOGLE_API_KEY")
            or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY")
        )
        if len(releases) > 0 and google_api_key:
            try:
                from google import genai
                from google.genai import types
                
                print(f"[pib-scraper] Running server-side AI selection for UPSC relevance...")
                titles_payload = "\n".join([f"{i}: [{r['ministry']}] {r['title']}" for i, r in enumerate(releases)])
                prompt = f"""You are a top-tier UPSC Civil Services Exam preparation mentor.
Analyze the following list of PIB press release titles and identify which ones are highly important for UPSC candidates (GS Paper 1, 2, 3, or 4 syllabus). 
Exclude routine greetings, sports awards, congratulations, local events, condolences, routine postings, or appointments. 
Focus on policies, schemes, reports, bilateral MoUs, national achievements, infrastructure projects, technology launches, or economic updates.

Return ONLY a RAW JSON array of integers representing the indices of the selected high-yield titles. E.g.: [0, 2, 5]

TITLES LIST:
{titles_payload}"""
                client_genai = genai.Client(api_key=google_api_key, http_options={'api_version': 'v1beta'})
                response = client_genai.models.generate_content(
                    model='gemini-2.5-flash',
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        max_output_tokens=8192,
                        response_mime_type="application/json"
                    )
                )
                
                clean_text = re.sub(r'```json', '', response.text)
                clean_text = re.sub(r'```', '', clean_text).strip()
                
                try:
                    selected_indices = json.loads(clean_text)
                except Exception:
                    import json_repair
                    selected_indices = json_repair.loads(clean_text)
                if isinstance(selected_indices, list):
                    for idx in selected_indices:
                        if 0 <= idx < len(releases):
                            releases[idx]["selected"] = True
                    print(f"[pib-scraper] AI auto-selected {len(selected_indices)} releases.")
                    
            except Exception as e:
                print(f"[pib-scraper] Failed to auto-suggest UPSC releases via Gemini: {e}")
                
        return {"releases": releases}


class PIBProcessRequest(BaseModel):
    date: str
    releases: List[Dict[str, Any]]

async def fetch_release_text(prid: str) -> str:
    url = f"https://www.pib.gov.in/PressReleasePage.aspx?PRID={prid}"
    async with httpx.AsyncClient(follow_redirects=True) as client:
        res = await client.get(url, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        }, timeout=30.0)
        
        if res.status_code != 200:
            raise Exception(f"Failed to fetch detail page for PRID {prid}: {res.status_code}")
            
        html = res.text
        pdf_div_start = html.find('id="PdfDiv"')
        if pdf_div_start == -1:
            raise Exception(f"Detail page for PRID {prid} is missing id=\"PdfDiv\" content container.")

        div_start = html.rfind('<div', 0, pdf_div_start)
        open_divs = 0
        pos = div_start
        pdf_div_content = ""

        while pos < len(html):
            next_open = html.find('<div', pos)
            next_close = html.find('</div>', pos)

            if next_close == -1: break
            if next_open != -1 and next_open < next_close:
                open_divs += 1
                pos = next_open + 4
            else:
                open_divs -= 1
                pos = next_close + 6
                if open_divs == 0:
                    pdf_div_content = html[div_start:pos]
                    break
                    
        clean_html = re.sub(r'<style[^>]*>[\s\S]*?</style>', '', pdf_div_content, flags=re.IGNORECASE)
        clean_html = re.sub(r'<script[^>]*>[\s\S]*?</script>', '', clean_html, flags=re.IGNORECASE)
        clean_html = re.sub(r'</tr>', '\n', clean_html, flags=re.IGNORECASE)
        clean_html = re.sub(r'</p>', '\n\n', clean_html, flags=re.IGNORECASE)
        clean_html = re.sub(r'<br\s*/?>', '\n', clean_html, flags=re.IGNORECASE)
        clean_html = re.sub(r'</div>', '\n', clean_html, flags=re.IGNORECASE)
        clean_html = re.sub(r'<[^>]+>', ' ', clean_html)
        clean_html = clean_html.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&quot;', '"').replace('&#39;', "'")
        clean_html = clean_html.replace('&lt;', '<').replace('&gt;', '>')
        clean_html = clean_html.replace('\r\n', '\n')
        clean_html = re.sub(r'\n\s*\n', '\n\n', clean_html)
        return clean_html.strip()

@router.post("/pib/process", dependencies=[Depends(require_permission(Scope.ADMIN))])
async def pib_process(req: PIBProcessRequest):
    if not req.date or not req.releases or not isinstance(req.releases, list) or len(req.releases) == 0:
        raise HTTPException(status_code=400, detail="Missing date or releases array")
        
    google_api_key = (
        os.environ.get("GEMINI_API_KEY")
        or getattr(settings, "GEMINI_API_KEY", None)
        or os.environ.get("GOOGLE_API_KEY")
        or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY")
    )
    open_router_key = os.environ.get("OPENROUTER_API_KEY") or getattr(settings, "OPENROUTER_API_KEY", None)
    
    if not google_api_key and not open_router_key:
        raise HTTPException(status_code=500, detail="Missing AI API credentials in backend.")
        
    processed = []
    errors = []
    
    from google import genai
    from google.genai import types
    
    for release in req.releases:
        prid = release.get("prid")
        original_title = release.get("title")
        ministry = release.get("ministry")
        
        print(f"[pib-scraper] Processing PRID: {prid} - {original_title}")
        try:
            raw_content = await fetch_release_text(prid)
            
            stage = "ai-synthesis"
            prompt = f"""You are a top-tier UPSC Civil Services Examiner. 
Analyze the following official Press Information Bureau (PIB) press release from "{ministry}". 
Provide a high-yield, comprehensive UPSC-focused summary suitable for Civil Services candidates.

You MUST format your entire response as a RAW JSON object containing:
- title (String): A descriptive UPSC syllabus-aligned topic name.
- tags (Array of Strings): 2-4 syllabus tags (e.g. ["GS3", "Economy", "Infrastructure"]).
- content (String): A detailed UPSC Mains analysis in markdown format. 

CRITICAL: In the 'content' string, use markdown headers (### Context, ### Key Highlights, ### Implications, ### Mains Takeaways) and bullet points to structure the analysis. Filter out Hindi translations, links, and minor administrative references.

PIB RELEASE CONTENT:
{raw_content}"""

            ai_result_text = ""
            if google_api_key:
                try:
                    client_genai = genai.Client(api_key=google_api_key, http_options={'api_version': 'v1beta'})
                    response = client_genai.models.generate_content(
                        model='gemini-2.5-flash',
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            max_output_tokens=8192,
                            response_mime_type="application/json"
                        )
                    )
                    ai_result_text = response.text.strip()
                except Exception as gemini_err:
                    print(f"[pib-scraper] Gemini processing failed: {gemini_err}. Initiating OpenRouter fallback...")
                    
            if not ai_result_text and open_router_key:
                async with httpx.AsyncClient() as client:
                    or_res = await client.post("https://openrouter.ai/api/v1/chat/completions", headers={
                        "Authorization": f"Bearer {open_router_key}",
                        "Content-Type": "application/json"
                    }, json={
                        "model": "openai/gpt-4o-mini",
                        "messages": [
                            {"role": "system", "content": "You are a top-tier UPSC Civil Services Examiner."},
                            {"role": "user", "content": prompt}
                        ]
                    })
                    if or_res.status_code == 200:
                        or_data = or_res.json()
                        ai_result_text = or_data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
                    else:
                        raise Exception(f"OpenRouter request failed: {or_res.text}")
                        
            if not ai_result_text:
                raise Exception("Both primary Gemini and OpenRouter fallback failed to synthesize content.")
                
            clean_text = re.sub(r'^```json\s*', '', ai_result_text)
            clean_text = re.sub(r'\s*```$', '', clean_text).strip()
            try:
                parsed_result = json.loads(clean_text)
            except Exception as json_err:
                print(f"[pib-scraper] Direct json.loads failed ({json_err}). Using json_repair...")
                import json_repair
                parsed_result = json_repair.loads(clean_text)
            
            u_title = parsed_result.get("title", original_title)
            u_tags = [str(t).lower().strip() for t in parsed_result.get("tags", []) if str(t).strip()]
            from app.api.extract_advanced import clean_html_to_markdown
            u_content = clean_html_to_markdown(parsed_result.get("content", ""))
            
            if not u_content:
                raise Exception("AI successfully parsed text but output empty summary content.")
                
            stage = "firestore-write"
            from google.cloud import firestore
            print(f"[pib-scraper] Saving {prid} to Firestore collection 'current_affairs'...")
            doc_ref = db.collection("current_affairs").document()
            doc_ref.set({
                "title": u_title,
                "source": "PIB Release",
                "content": u_content,
                "tags": u_tags,
                "publishDate": req.date,
                "pibId": str(prid),
                "createdAt": firestore.SERVER_TIMESTAMP
            })
            
            stage = "vectorize"
            print(f"[pib-scraper] Vectorizing {doc_ref.id} and syncing to Pinecone...")
            text_to_embed = f"{u_title}\n{u_content[:5000]}"
            vectorized = False
            try:
                vector = await generate_upsc_identity(text_to_embed)
                pinecone_api_key = os.environ.get("PINECONE_API_KEY") or getattr(settings, "PINECONE_API_KEY", None)
                if pinecone_api_key:
                    from pinecone import Pinecone
                    pc = Pinecone(api_key=pinecone_api_key)
                    index = pc.Index('current-affairs')
                    index.upsert(vectors=[{
                        "id": doc_ref.id,
                        "values": vector,
                        "metadata": {
                            "title": u_title,
                            "source": "PIB Release",
                            "content": u_content[:5000],
                            "publish_date": req.date
                        }
                    }])
                    vectorized = True
            except Exception as v_error:
                print(f"[pib-scraper] Failed to vectorize article {doc_ref.id}: {v_error}")
                
            processed.append({"prid": prid, "title": u_title, "id": doc_ref.id, "vectorized": vectorized})
            
        except Exception as e:
            import traceback
            traceback.print_exc()
            print(f"[pib-scraper] Error processing PRID {prid}: {e}")
            errors.append({"prid": prid, "title": original_title, "error": str(e)})
            
    return {"success": True, "processed": processed, "errors": errors}


@router.post("/xray-pdf-parse", dependencies=[Depends(require_permission(Scope.ADMIN))])
async def xray_pdf_parse(file: UploadFile = File(...)):
    if not file:
        raise HTTPException(status_code=400, detail="Missing Target PDF Documentation Matrix.")
        
    buffer = await file.read()
    
    try:
        from app.api.extract_advanced import extract_raw_text, get_pdf_cache, set_pdf_cache
    except ImportError:
        raise HTTPException(status_code=500, detail="Extraction utilities unavailable.")
        
    cached_text = await get_pdf_cache(buffer, 'raw_text')
    if cached_text and len(cached_text.strip()) > 50:
        return {"success": True, "text": cached_text}
        
    extracted_text = ""
    try:
        extracted_text = await asyncio.to_thread(extract_raw_text, buffer)
    except Exception as err:
        print(f"Native fitz extraction failed, falling back to Deep Vision OCR: {err}")
        
    if extracted_text and len(extracted_text.strip()) > 50:
        await set_pdf_cache(buffer, 'raw_text', extracted_text)
        return {"success": True, "text": extracted_text}
        
    print("PDF appears to be rasterized or scanned. Routing to Gemini OCR...")
    api_key = (
        os.environ.get("GEMINI_API_KEY")
        or getattr(settings, "GEMINI_API_KEY", None)
        or os.environ.get("GOOGLE_API_KEY")
        or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY")
    )
    if not api_key:
        raise HTTPException(status_code=500, detail="Fatal Error: Missing Native API Credentials.")
        
    try:
        from google import genai
        from google.genai import types as genai_types
        client = genai.Client(api_key=api_key, http_options={'api_version': 'v1beta'})
        
        prompt = "Extract absolutely all text mechanically from this academic PDF document exactly matching its linear layout natively. Do not summarize, skip, or format using markdown. Process and extract raw content seamlessly across every page."
        
        response = await client.aio.models.generate_content(
            model='gemini-2.5-flash',
            contents=[
                prompt,
                genai_types.Part.from_bytes(data=buffer, mime_type="application/pdf")
            ]
        )
        response_text = response.text.strip() if response.text else ""
        
        if not response_text or len(response_text) < 50:
            raise Exception("Extraction architecture yielded insufficient matrices. Document may be natively locked or purely blank.")
            
        await set_pdf_cache(buffer, 'raw_text', response_text)
        return {"success": True, "text": response_text}
    except Exception as e:
        print("PDF Flash Extractor Node Panic:", e)
        raise HTTPException(status_code=500, detail=str(e) or "Hardware or Network execution layer dropped.")

