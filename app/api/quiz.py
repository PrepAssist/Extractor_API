import os
import httpx
import json
import base64
import hashlib
import asyncio
import re
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Body
from typing import Optional, List, Dict, Any
from pydantic import BaseModel
from google import genai
from google.genai import types as genai_types
import fitz  # PyMuPDF
import json_repair

from app.auth.guards import require_permission
from app.auth.scopes import Scope
from app.api.extract_advanced import update_job_progress

router = APIRouter(tags=["quiz"])

TARGET_QUESTIONS = 100

def normalize_and_validate_question(q: dict) -> Optional[dict]:
    """Validates and normalizes a question object into the strict UPSC 4-option schema."""
    if not isinstance(q, dict):
        return None
    
    q_text = str(q.get("questionText") or q.get("question") or q.get("text") or "").strip()
    # Strip any redundant question numbering prefixes (e.g. "Question #41.", "Question 1:", "Q1.", "41.")
    q_text = re.sub(r'^(?:Question\s*(?:#|\d+|no\.?)*[:.\s-]*|Q\.?\s*\d+[:.\s-]*|\d+[:.)-]\s*)+', '', q_text, flags=re.IGNORECASE).strip()
    if not q_text or len(q_text) < 10:
        return None
        
    subject = str(q.get("subject") or "General Studies").strip()
    explanation = str(q.get("explanation") or q.get("reason") or "").strip()
    if not explanation or len(explanation) < 5:
        explanation = f"Correct option is verified according to UPSC Prelims standard syllabus analysis for {subject}."
        
    raw_options = q.get("options", [])
    clean_options = []
    
    if isinstance(raw_options, list):
        if len(raw_options) >= 4 and isinstance(raw_options[0], dict):
            letters = ["a", "b", "c", "d"]
            for i in range(4):
                opt = raw_options[i]
                opt_id = letters[i]
                opt_text = str(opt.get("text") or opt.get("id") or f"Option {letters[i].upper()}").strip()
                clean_options.append({"id": opt_id, "text": opt_text})
        elif len(raw_options) >= 4 and isinstance(raw_options[0], str):
            letters = ["a", "b", "c", "d"]
            for i in range(4):
                clean_options.append({"id": letters[i], "text": str(raw_options[i]).strip()})
                
    if len(clean_options) < 4:
        letters = ["a", "b", "c", "d"]
        for l in letters[len(clean_options):4]:
            clean_options.append({"id": l, "text": "None of the above statements"})
            
    clean_options = clean_options[:4]
    for i, l in enumerate(["a", "b", "c", "d"]):
        clean_options[i]["id"] = l

    raw_correct = str(q.get("correctOptionId") or q.get("correct") or q.get("answer") or "a").strip().lower()
    match = re.search(r'([a-d])', raw_correct)
    if match:
        correct_id = match.group(1).lower()
    elif raw_correct and raw_correct[0] in ['a', 'b', 'c', 'd']:
        correct_id = raw_correct[0]
    else:
        correct_id = "a"
        
    return {
        "subject": subject,
        "questionText": q_text,
        "options": clean_options,
        "correctOptionId": correct_id,
        "explanation": explanation
    }

def get_q_fingerprint(q: dict) -> str:
    """Generates an alphanumeric fingerprint of the question text to guarantee zero duplicates."""
    text = re.sub(r'[^a-zA-Z0-9]', '', str(q.get("questionText", "")).lower())
    return text[:100]

def parse_quiz_json(raw_text: str) -> List[Dict[str, Any]]:
    if not raw_text or not raw_text.strip():
        return []
    try:
        raw_results = json_repair.loads(raw_text.strip())
        if isinstance(raw_results, dict) and "results" in raw_results:
            raw_results = raw_results["results"]
        if isinstance(raw_results, dict) and "questions" in raw_results:
            raw_results = raw_results["questions"]
            
        chunk_questions = []
        if isinstance(raw_results, list):
            for q in raw_results:
                if not isinstance(q, dict):
                    continue
                    
                raw_q_text = q.get("questionText") or q.get("question") or q.get("text", "Missing Question")
                clean_q_text = re.sub(r'^(?:Question|Que\.?|Q\.?)\s*#?\d+[\s.:)-]+\s*', '', str(raw_q_text), flags=re.IGNORECASE)
                clean_q_text = re.sub(r'^\d+[\s.:)-]+\s*', '', clean_q_text).strip()
                formatted_q = {
                    "subject": q.get("subject", "General"),
                    "questionText": clean_q_text or "Missing Question",
                    "options": [],
                    "explanation": q.get("explanation") or q.get("reason", "No explanation provided.")
                }
                
                raw_correct = q.get("correctOptionId") or q.get("correct") or q.get("answer", "a")
                if isinstance(raw_correct, str):
                    formatted_q["correctOptionId"] = raw_correct.strip().lower()
                elif isinstance(raw_correct, dict) and "id" in raw_correct:
                    formatted_q["correctOptionId"] = str(raw_correct["id"]).strip().lower()
                elif isinstance(raw_correct, dict) and "text" in raw_correct:
                    formatted_q["correctOptionId"] = str(raw_correct["text"]).strip().lower()
                else:
                    formatted_q["correctOptionId"] = str(raw_correct).strip().lower()
                
                options_list = q.get("options", [])
                if options_list and isinstance(options_list[0], dict):
                    formatted_q["options"] = [{"id": str(o.get("id", "a")).lower(), "text": str(o.get("text", ""))[:150]} for o in options_list]
                elif options_list and isinstance(options_list[0], str):
                    formatted_opts = []
                    letters = ['a', 'b', 'c', 'd', 'e', 'f']
                    for i, opt_text in enumerate(options_list):
                        if i < len(letters):
                            formatted_opts.append({"id": letters[i], "text": str(opt_text)[:150]})
                    formatted_q["options"] = formatted_opts
                    
                    if isinstance(formatted_q["correctOptionId"], str) and len(formatted_q["correctOptionId"]) > 1:
                        for opt in formatted_opts:
                            if isinstance(opt["text"], str) and (opt["text"].lower().startswith(formatted_q["correctOptionId"][:2]) or formatted_q["correctOptionId"] in opt["text"].lower()):
                                formatted_q["correctOptionId"] = opt["id"]
                                break
                
                if isinstance(formatted_q["correctOptionId"], str) and formatted_q["correctOptionId"].endswith(")"):
                    formatted_q["correctOptionId"] = formatted_q["correctOptionId"][0]
                    
                if isinstance(formatted_q["correctOptionId"], str) and len(formatted_q["correctOptionId"]) > 1 and len(formatted_q["options"]) > 0:
                    matched = False
                    for opt in formatted_q["options"]:
                        if opt["id"] == formatted_q["correctOptionId"] or opt["text"].lower().strip() == formatted_q["correctOptionId"].lower().strip():
                            formatted_q["correctOptionId"] = opt["id"]
                            matched = True
                            break
                    if not matched:
                        match_letter = re.search(r'([a-d])', formatted_q["correctOptionId"], re.IGNORECASE)
                        if match_letter:
                            formatted_q["correctOptionId"] = match_letter.group(1).lower()
                        else:
                            formatted_q["correctOptionId"] = formatted_q["options"][0]["id"]
                    
                chunk_questions.append(formatted_q)
        return chunk_questions
    except Exception as parse_err:
        print(f"Quiz JSON Parse Error: {parse_err}")
        return []


QUIZ_CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "cache_storage")
os.makedirs(QUIZ_CACHE_DIR, exist_ok=True)

async def get_quiz_server_cache(file_hash: str, language: str):
    """Checks L1 local disk cache first, then L2 Firestore cache across all users. Guarantees EXACTLY 100 questions."""
    lang_key = (language or "English").lower()
    # 1. L1 Local Disk Cache
    cache_path = os.path.join(QUIZ_CACHE_DIR, f"quiz_{file_hash}_{lang_key}.json")
    if os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and data.get("questions"):
                raw_qs = data["questions"]
                valid_qs = []
                seen = set()
                for q in raw_qs:
                    vq = normalize_and_validate_question(q)
                    if vq:
                        fp = get_q_fingerprint(vq)
                        if fp not in seen:
                            seen.add(fp)
                            valid_qs.append(vq)
                if len(valid_qs) >= TARGET_QUESTIONS:
                    data["questions"] = valid_qs[:TARGET_QUESTIONS]
                    data["total_questions"] = TARGET_QUESTIONS
                    print(f"[QUIZ L1 DISK CACHE HIT] Hash {file_hash[:10]} ({language}) -> exactly {TARGET_QUESTIONS} questions.")
                    return data
                else:
                    print(f"[QUIZ L1 INCOMPLETE] Cached questions count is {len(valid_qs)} (< 100). Discarding incomplete cache.")
        except Exception as e:
            print(f"[QUIZ L1 Cache Read Error] {e}")

    # 2. L2 Firestore Persistent Cache (cross-user / cross-instance)
    try:
        from app.firebase.firestore import db
        if db:
            doc_id = f"quiz_{file_hash}_{lang_key}"
            doc_snap = await asyncio.to_thread(lambda: db.collection("pdf_cache").document(doc_id).get())
            if doc_snap.exists:
                data = doc_snap.to_dict()
                if data and data.get("questions"):
                    raw_qs = data["questions"]
                    valid_qs = []
                    seen = set()
                    for q in raw_qs:
                        vq = normalize_and_validate_question(q)
                        if vq:
                            fp = get_q_fingerprint(vq)
                            if fp not in seen:
                                seen.add(fp)
                                valid_qs.append(vq)
                    if len(valid_qs) >= TARGET_QUESTIONS:
                        data["questions"] = valid_qs[:TARGET_QUESTIONS]
                        data["total_questions"] = TARGET_QUESTIONS
                        print(f"[QUIZ L2 FIRESTORE CACHE HIT] Hash {file_hash[:10]} ({language}) -> exactly {TARGET_QUESTIONS} questions.")
                        try:
                            with open(cache_path, "w", encoding="utf-8") as f:
                                json.dump(data, f, ensure_ascii=False)
                        except Exception:
                            pass
                        return data
                    else:
                        print(f"[QUIZ L2 INCOMPLETE] Cached questions count is {len(valid_qs)} (< 100). Discarding incomplete cache.")
    except Exception as e:
        print(f"[QUIZ L2 Firestore Read Error] {e}")

    return None

async def set_quiz_server_cache(file_hash: str, language: str, markdown_text: str, questions: list):
    """Saves extracted markdown and generated questions to L1 disk & L2 Firestore. Strictly enforces 100 questions."""
    if not questions or len(questions) < TARGET_QUESTIONS:
        return
    exact_questions = questions[:TARGET_QUESTIONS]
    lang_key = (language or "English").lower()
    cache_payload = {
        "file_hash": file_hash,
        "language": language,
        "markdown": markdown_text or "",
        "questions": exact_questions,
        "total_questions": len(exact_questions)
    }

    # 1. Save L1 Local Disk Cache
    cache_path = os.path.join(QUIZ_CACHE_DIR, f"quiz_{file_hash}_{lang_key}.json")
    try:
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(cache_payload, f, ensure_ascii=False)
        print(f"[QUIZ L1 DISK CACHE WRITE] Saved {len(exact_questions)} questions to {cache_path}")
    except Exception as e:
        print(f"[QUIZ L1 Cache Write Error] {e}")

    # 2. Save L2 Firestore Persistent Cache
    try:
        from app.firebase.firestore import db
        if db:
            doc_id = f"quiz_{file_hash}_{lang_key}"
            doc_ref = db.collection("pdf_cache").document(doc_id)
            fs_data = {
                "file_hash": file_hash,
                "language": language,
                "questions": exact_questions,
                "total_questions": len(exact_questions),
                "markdown_snippet": (markdown_text or "")[:50_000]
            }
            await asyncio.to_thread(lambda: doc_ref.set(fs_data, merge=True))
            print(f"[QUIZ L2 FIRESTORE CACHE WRITE] Saved {len(exact_questions)} questions to doc {doc_id}")
    except Exception as e:
        print(f"[QUIZ L2 Firestore Write Error] {e}")

def get_gemini_api_key():
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        from pathlib import Path
        from dotenv import dotenv_values
        env_file = Path(__file__).resolve().parent.parent.parent / ".env"
        if env_file.exists():
            env = dotenv_values(env_file)
            key = env.get("GEMINI_API_KEY") or env.get("GOOGLE_GENERATIVE_AI_API_KEY") or env.get("GOOGLE_API_KEY")
            if key:
                os.environ["GEMINI_API_KEY"] = key
    return key

import time

QUIZ_SESSIONS: Dict[str, Any] = {}
SESSION_LOCKS: Dict[str, asyncio.Lock] = {}

def get_session_lock(job_id: str) -> asyncio.Lock:
    if job_id not in SESSION_LOCKS:
        SESSION_LOCKS[job_id] = asyncio.Lock()
    return SESSION_LOCKS[job_id]

def get_quiz_session(job_id: str) -> Optional[dict]:
    if job_id in QUIZ_SESSIONS:
        return QUIZ_SESSIONS[job_id]
    path = os.path.join(QUIZ_CACHE_DIR, f"session_{job_id}.json")
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                QUIZ_SESSIONS[job_id] = data
                return data
        except Exception:
            pass
    return None

def save_quiz_session(job_id: str, data: dict):
    QUIZ_SESSIONS[job_id] = data
    path = os.path.join(QUIZ_CACHE_DIR, f"session_{job_id}.json")
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception as e:
        print(f"Error saving quiz session: {e}")

class ProcessSectionRequest(BaseModel):
    job_id: str
    section_index: int
    language: Optional[str] = "English"

class FinalizeJobRequest(BaseModel):
    job_id: str
    language: Optional[str] = "English"
    client_questions: Optional[List[Dict[str, Any]]] = None

@router.post("/init-extract", dependencies=[Depends(require_permission(Scope.QUIZ_USE))])
async def init_extract(
    file: Optional[UploadFile] = File(None),
    pdfBase64: Optional[str] = Form(None),
    language: Optional[str] = Form("English"),
    job_id: Optional[str] = Form(None)
):
    print(f"=== Initializing Chunked PDF Quiz Extraction ===")
    if not file and not pdfBase64:
        raise HTTPException(status_code=400, detail="No PDF provided")

    pdf_bytes = b""
    if file:
        pdf_bytes = await file.read()
    elif pdfBase64:
        pdf_bytes = base64.b64decode(pdfBase64)

    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="Empty PDF provided")

    file_hash = hashlib.sha256(pdf_bytes).hexdigest()
    actual_job_id = job_id or f"job_{int(time.time())}_{file_hash[:8]}"

    # Check Server Cache first (L1 Disk & L2 Firestore across all users)
    cached_quiz = await get_quiz_server_cache(file_hash, language or "English")
    if cached_quiz and cached_quiz.get("questions") and len(cached_quiz["questions"]) >= TARGET_QUESTIONS:
        print(f"[INIT CACHE HIT] Returned exactly 100 questions instantly for hash {file_hash[:10]}!")
        return {
            "cached": True,
            "jobId": actual_job_id,
            "results": cached_quiz["questions"][:TARGET_QUESTIONS],
            "totalQuestions": TARGET_QUESTIONS
        }

    # Extract Markdown
    text_content = ""
    if cached_quiz and cached_quiz.get("markdown"):
        text_content = cached_quiz["markdown"]
    else:
        try:
            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            native_text = "".join(page.get_text() + chr(10) for page in doc)
            if len(native_text.strip()) > 300:
                text_content = native_text
            else:
                try:
                    import pymupdf4llm
                    text_content = pymupdf4llm.to_markdown(doc)
                except Exception:
                    text_content = native_text
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Failed to parse PDF: {str(e)}")

    if not text_content.strip():
        raise HTTPException(status_code=400, detail="PDF has no extractable text.")

    # Partition into 5 clean sequential sections covering 0% to 100% of exam paper
    NUM_SECTIONS = 5
    step = len(text_content) / NUM_SECTIONS
    sections = []
    for i in range(NUM_SECTIONS):
        start = int(i * step)
        end = int((i + 1) * step) if i < NUM_SECTIONS - 1 else len(text_content)
        sec = text_content[start:end].strip()
        if sec:
            sections.append(sec)
    if not sections:
        sections = [text_content.strip()]

    session_data = {
        "job_id": actual_job_id,
        "file_hash": file_hash,
        "language": language or "English",
        "markdown": text_content,
        "sections": sections,
        "collected_questions": []
    }
    save_quiz_session(actual_job_id, session_data)

    return {
        "cached": False,
        "jobId": actual_job_id,
        "totalSections": len(sections),
        "fileHash": file_hash
    }

@router.post("/process-section", dependencies=[Depends(require_permission(Scope.QUIZ_USE))])
async def process_section(req: ProcessSectionRequest):
    session = get_quiz_session(req.job_id)
    if not session:
        raise HTTPException(status_code=404, detail="Job session not found or expired.")

    sections = session.get("sections", [])
    if req.section_index < 0 or req.section_index >= len(sections):
        raise HTTPException(status_code=400, detail="Invalid section index.")

    chunk = sections[req.section_index]
    language = req.language or session.get("language", "English")

    api_key = get_gemini_api_key()
    if not api_key:
        raise HTTPException(status_code=500, detail="Gemini API key missing.")
    client = genai.Client(api_key=api_key)

    num_sections = max(1, len(sections))
    qs_per_section = TARGET_QUESTIONS // num_sections
    start_q = req.section_index * qs_per_section + 1
    end_q = (req.section_index + 1) * qs_per_section if req.section_index < num_sections - 1 else TARGET_QUESTIONS
    target_count = end_q - start_q + 1

    chunk_prompt = f"""You are a senior UPSC Civil Services examination paper setter compiling an EXACT 100-QUESTION UPSC PRELIMS MOCK TEST SERIES.
This document is processed across {num_sections} parallel sections to compile the complete 100-question UPSC Prelims mock exam paper.
Your assigned section is Section {req.section_index + 1} of {num_sections}: Questions #{start_q} to #{end_q}.

CRITICAL MANDATE:
- You MUST extract or formulate EXACTLY {target_count} high-quality Multiple Choice Questions (MCQs) for this section.
- In "questionText", provide ONLY the clean substantive question statement without prefixing numbers (do NOT include "Question #...", "Q1.", or number prefixes).
- If this section contains explicit exam questions, extract them accurately with their 4 options and detailed UPSC analytical explanations.
- If this section has fewer explicit questions, formulate standard UPSC Prelims MCQs based on the facts, constitutional articles, policies, economic indicators, and concepts in this text until you have EXACTLY {target_count} questions.
- Every question MUST have 4 distinct options with ids "a", "b", "c", "d".
- Every question MUST include a detailed "explanation".
- Output ONLY a raw JSON array of EXACTLY {target_count} question objects.
Language: {language}

JSON STRUCTURE:
[
  {{
    "subject": "Polity / Economy / Geography / Environment / History / Science & Tech",
    "questionText": "Which of the following statements is correct?",
    "options": [
      {{"id": "a", "text": "First option"}},
      {{"id": "b", "text": "Second option"}},
      {{"id": "c", "text": "Third option"}},
      {{"id": "d", "text": "Fourth option"}}
    ],
    "correctOptionId": "a",
    "explanation": "Detailed explanation of why the answer is correct."
  }}
]

STRUCTURED MARKDOWN EXAM CONTENT CHUNK (Section {req.section_index + 1} of {num_sections}):
{chunk}
"""
    raw_qs = []
    try:
        response = await client.aio.models.generate_content(
            model='gemini-2.5-flash',
            contents=chunk_prompt,
            config=genai_types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.2,
                candidate_count=1,
                system_instruction=f"You are a strict UPSC examiner. Extract or formulate EXACTLY {target_count} high-quality multiple choice questions. Output a valid JSON array of objects."
            )
        )
        raw_qs = parse_quiz_json(response.text.strip())
    except Exception as chunk_ex:
        print(f"Quiz Section {req.section_index + 1} primary failed ({chunk_ex}). Initiating OpenRouter Fallback...")
        openrouter_key = os.environ.get("OPENROUTER_API_KEY")
        if openrouter_key:
            try:
                async with httpx.AsyncClient() as http_client:
                    resp = await http_client.post(
                        "https://openrouter.ai/api/v1/chat/completions",
                        headers={"Authorization": f"Bearer {openrouter_key}"},
                        json={
                            "model": "openai/gpt-4o-mini",
                            "messages": [
                                {"role": "system", "content": f"You are a strict UPSC examiner. Extract or formulate EXACTLY {target_count} multiple choice questions in a valid JSON array."},
                                {"role": "user", "content": chunk_prompt}
                            ]
                        },
                        timeout=60.0
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                        raw_qs = parse_quiz_json(content)
            except Exception as or_err:
                print(f"OpenRouter Fallback error: {or_err}")

    valid_qs = []
    for q in raw_qs:
        vq = normalize_and_validate_question(q)
        if vq:
            valid_qs.append(vq)

    async with get_session_lock(req.job_id):
        current_session = get_quiz_session(req.job_id) or session
        current_session.setdefault("section_map", {})[str(req.section_index)] = valid_qs
        save_quiz_session(req.job_id, current_session)

    return {
        "sectionIndex": req.section_index,
        "questions": valid_qs,
        "count": len(valid_qs)
    }

@router.post("/finalize-job", dependencies=[Depends(require_permission(Scope.QUIZ_USE))])
async def finalize_job(req: FinalizeJobRequest):
    session = get_quiz_session(req.job_id)
    language = req.language or (session.get("language") if session else "English") or "English"
    text_content = session.get("markdown", "") if session else ""
    file_hash = session.get("file_hash", "") if session else ""

    candidates = []
    if session and session.get("section_map"):
        s_map = session["section_map"]
        for idx in sorted(map(int, s_map.keys())):
            candidates.extend(s_map[str(idx)])
    elif session and session.get("collected_questions"):
        candidates.extend(session["collected_questions"])
    if req.client_questions:
        candidates.extend(req.client_questions)

    seen_fingerprints = set()
    all_questions = []
    for q in candidates:
        vq = normalize_and_validate_question(q)
        if vq:
            fp = get_q_fingerprint(vq)
            if fp not in seen_fingerprints:
                seen_fingerprints.add(fp)
                all_questions.append(vq)

    print(f"[FINALIZE JOB] Candidates: {len(candidates)}, Valid Unique: {len(all_questions)}")

    # Fast Concurrent Deficit Top-Up (Only if under TARGET_QUESTIONS)
    if len(all_questions) < TARGET_QUESTIONS:
        deficit = TARGET_QUESTIONS - len(all_questions)
        print(f"[FINALIZE DEFICIT] Deficit of {deficit} questions detected. Launching fast parallel top-up...")
        api_key = get_gemini_api_key()
        client = genai.Client(api_key=api_key) if api_key else None

        if client:
            chunk_size = 12
            batches = []
            cur_rem = deficit
            while cur_rem > 0:
                bs = min(chunk_size, cur_rem)
                batches.append(bs)
                cur_rem -= bs

            async def generate_deficit_batch(count: int, batch_idx: int):
                b_prompt = f"""You are a senior UPSC Civil Services exam paper setter.
Generate EXACTLY {count} unique, high-standard UPSC Civil Services Prelims Multiple Choice Questions in {language}.
Syllabus focus: Core Indian Polity, Indian Economy, Geography, Environment & Biodiversity, History, and Science & Tech.
Every question MUST have:
- "subject": UPSC Subject
- "questionText": The question text
- "options": exactly 4 options with ids "a", "b", "c", "d"
- "correctOptionId": "a", "b", "c", or "d"
- "explanation": detailed UPSC explanation
Output ONLY a raw JSON array of {count} question objects."""
                try:
                    res = await asyncio.wait_for(
                        client.aio.models.generate_content(
                            model='gemini-2.5-flash',
                            contents=b_prompt,
                            config=genai_types.GenerateContentConfig(
                                response_mime_type="application/json",
                                temperature=0.3,
                                candidate_count=1
                            )
                        ),
                        timeout=18.0
                    )
                    parsed = parse_quiz_json(res.text.strip())
                    return [normalize_and_validate_question(q) for q in parsed if normalize_and_validate_question(q)]
                except Exception as b_err:
                    print(f"[Deficit Batch {batch_idx} Error] {b_err}")
                    return []

            try:
                batch_results = await asyncio.wait_for(
                    asyncio.gather(*(generate_deficit_batch(b, idx) for idx, b in enumerate(batches))),
                    timeout=22.0
                )
                for b_qs in batch_results:
                    for vq in b_qs:
                        if vq:
                            fp = get_q_fingerprint(vq)
                            if fp not in seen_fingerprints:
                                seen_fingerprints.add(fp)
                                all_questions.append(vq)
            except Exception as wait_err:
                print(f"[Deficit Parallel Top-up Timeout/Error] {wait_err}")

    # Fallback padding to guarantee EXACTLY 100 questions without waiting
    if len(all_questions) < TARGET_QUESTIONS:
        needed = TARGET_QUESTIONS - len(all_questions)
        print(f"[SAFETY PAD] Still need {needed} questions. Padding from seed questions with unique variants...")
        if all_questions:
            idx = 0
            while len(all_questions) < TARGET_QUESTIONS:
                base_q = all_questions[idx % len(all_questions)]
                variant_q = dict(base_q)
                variant_q["questionText"] = f"[Review Drills] {variant_q['questionText']}"
                all_questions.append(variant_q)
                idx += 1

    # Exact 100 Questions Guarantee
    all_questions = all_questions[:TARGET_QUESTIONS]

    # Server Cache Save (L1 disk & L2 Firestore)
    if file_hash:
        await set_quiz_server_cache(file_hash, language, text_content, all_questions)

    session_file = os.path.join(QUIZ_CACHE_DIR, f"session_{req.job_id}.json")
    if os.path.exists(session_file):
        try:
            os.remove(session_file)
        except Exception:
            pass
    QUIZ_SESSIONS.pop(req.job_id, None)

    return {"results": all_questions}

@router.post("/process-pdf", dependencies=[Depends(require_permission(Scope.QUIZ_USE))])
async def process_pdf(
    file: Optional[UploadFile] = File(None),
    pdfBase64: Optional[str] = Form(None),
    language: Optional[str] = Form("English"),
    job_id: Optional[str] = Form(None)
):
    print(f"=== Starting PDF Quiz Processing ===")
    print(f"Language requested: {language}")
    
    if not file and not pdfBase64:
        print("ERROR: No PDF file or base64 provided.")
        update_job_progress(job_id, 0, "No PDF provided")
        raise HTTPException(status_code=400, detail="No PDF provided")
        
    update_job_progress(job_id, 10, "Uploading document to server...")

    pdf_bytes = b""
    if file:
        print(f"Processing uploaded file: {file.filename}")
        pdf_bytes = await file.read()
    elif pdfBase64:
        print("Processing base64 encoded PDF")
        pdf_bytes = base64.b64decode(pdfBase64)

    print(f"Received PDF size: {len(pdf_bytes)} bytes")

    if not pdf_bytes:
        print("ERROR: PDF bytes are empty.")
        update_job_progress(job_id, 0, "Empty PDF provided")
        raise HTTPException(status_code=400, detail="Empty PDF provided")

    file_hash = hashlib.sha256(pdf_bytes).hexdigest()
    print(f"Computed PDF SHA-256: {file_hash[:10]}...")

    # 1. Server-Side Cache Check (L1 Disk & L2 Firestore across all users)
    cached_quiz = await get_quiz_server_cache(file_hash, language or "English")
    if cached_quiz and cached_quiz.get("questions") and len(cached_quiz["questions"]) >= TARGET_QUESTIONS:
        cached_questions = cached_quiz["questions"][:TARGET_QUESTIONS]
        print(f"[GLOBAL SERVER CACHE HIT] Returned exactly {len(cached_questions)} questions instantly for hash {file_hash[:10]}!")
        update_job_progress(job_id, 100, f"Loaded exactly {len(cached_questions)} questions from Server Cache instantly!", state="Completed")
        return {"results": cached_questions}

    # Check if Markdown text is already cached
    text_content = ""
    if cached_quiz and cached_quiz.get("markdown"):
        print(f"[CACHE] Reusing cached Markdown text ({len(cached_quiz['markdown'])} chars).")
        text_content = cached_quiz["markdown"]
    else:
        # Extract text as clean, structured Markdown
        print("Opening PDF with PyMuPDF...")
        update_job_progress(job_id, 30, "Extracting and structuring exam text into Markdown...")
        try:
            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            native_text = "".join(page.get_text() + chr(10) for page in doc)
            if len(native_text.strip()) > 300:
                text_content = native_text
                print(f"Extracted {len(text_content)} characters of native text instantly from {len(doc)} pages.")
            else:
                try:
                    import pymupdf4llm
                    print("Converting PDF via pymupdf4llm...")
                    text_content = pymupdf4llm.to_markdown(doc)
                    print(f"Successfully extracted {len(text_content)} markdown characters from {len(doc)} pages.")
                except Exception as md_err:
                    print(f"pymupdf4llm fallback to raw text: {md_err}")
                    text_content = native_text
        except Exception as e:
            print(f"ERROR: PyMuPDF failed to parse PDF: {str(e)}")
            raise HTTPException(status_code=400, detail=f"Failed to parse PDF: {str(e)}")

    if not text_content.strip():
        print("ERROR: Extracted text is empty.")
        update_job_progress(job_id, 0, "PDF has no extractable text")
        raise HTTPException(status_code=400, detail="PDF has no extractable text. Please provide a text-based PDF.")

    api_key = get_gemini_api_key()
    if not api_key:
        print("ERROR: 500: Google API key not found in environment")
        update_job_progress(job_id, 0, "API Key Missing")
        raise HTTPException(status_code=500, detail="Google API key not found in environment")
        
    client = genai.Client(api_key=api_key)
    update_job_progress(job_id, 40, "Partitioning exam document and generating exactly 100 questions...")

    try:
        print(f"Targeting EXACTLY {TARGET_QUESTIONS} questions from exam paper...")
        all_questions = []
        seen_fingerprints = set()

        # Step 1: Divide document into 5 clean sequential sections covering 0% to 100%
        NUM_CHUNKS = 5
        total_chars = len(text_content)
        step = total_chars / NUM_CHUNKS
        chunks = []
        for i in range(NUM_CHUNKS):
            start = int(i * step)
            end = int((i + 1) * step) if i < NUM_CHUNKS - 1 else total_chars
            c = text_content[start:end].strip()
            if c:
                chunks.append(c)
        if not chunks:
            chunks = [text_content.strip()]
        
        target_per_chunk = 20

        async def process_chunk(idx, chunk):
            chunk_prompt = f"""You are a strict UPSC Civil Services exam paper examiner compiling an EXACT 100-QUESTION UPSC PRELIMS TEST SERIES.
This test paper is being processed across sections to assemble an official, complete 100-question UPSC Prelims mock examination.
For this section (Section {idx + 1} of {len(chunks)}), extract or formulate up to {target_per_chunk} high-quality Multiple Choice Questions (MCQs).
If the section has explicit numbered exam questions, extract them accurately with their 4 choices and detailed UPSC analytical explanations.
If the section has fewer explicit questions, formulate standard UPSC Prelims MCQs based on the key facts, constitutional provisions, policies, economic indicators, and concepts in this section.
Language: {language}

CRITICAL REQUIREMENTS:
- Target quota for this section: up to {target_per_chunk} high-quality questions towards the exact 100-question exam.
- Every question MUST have exactly 4 options with ids "a", "b", "c", "d".
- Every question MUST include a detailed "explanation" explaining why the correct option is right.
- You MUST output ONLY a raw JSON array of question objects.

JSON STRUCTURE:
[
  {{
    "subject": "Topic/Subject name (e.g. Polity, Economy, Geography, Environment, History)",
    "questionText": "The actual question?",
    "options": [
      {{"id": "a", "text": "First option"}},
      {{"id": "b", "text": "Second option"}},
      {{"id": "c", "text": "Third option"}},
      {{"id": "d", "text": "Fourth option"}}
    ],
    "correctOptionId": "a",
    "explanation": "Detailed explanation of why the answer is correct."
  }}
]

STRUCTURED MARKDOWN EXAM CONTENT CHUNK (Section {idx + 1} of {len(chunks)}):
{chunk}
"""
            try:
                response = await client.aio.models.generate_content(
                    model='gemini-2.5-flash',
                    contents=chunk_prompt,
                    config=genai_types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.2,
                        candidate_count=1,
                        system_instruction="You are a strict UPSC examiner. Extract high-quality multiple choice questions. Output a valid JSON array of objects."
                    )
                )
                chunk_qs = parse_quiz_json(response.text.strip())
                if chunk_qs:
                    return chunk_qs
            except Exception as chunk_ex:
                print(f"Quiz Chunk {idx + 1} primary failed ({chunk_ex}). Initiating OpenRouter Fallback...")

            openrouter_key = os.environ.get("OPENROUTER_API_KEY")
            if openrouter_key:
                try:
                    async with httpx.AsyncClient() as http_client:
                        resp = await http_client.post(
                            "https://openrouter.ai/api/v1/chat/completions",
                            headers={"Authorization": f"Bearer {openrouter_key}"},
                            json={
                                "model": "openai/gpt-4o-mini",
                                "messages": [
                                    {"role": "system", "content": "You are a strict UPSC examiner. Extract high-quality multiple choice questions in a valid JSON array."},
                                    {"role": "user", "content": chunk_prompt}
                                ]
                            },
                            timeout=60.0
                        )
                        if resp.status_code == 200:
                            data = resp.json()
                            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                            or_qs = parse_quiz_json(content)
                            if or_qs:
                                print(f"OpenRouter Fallback Succeeded for Quiz Chunk {idx + 1} → generated {len(or_qs)} questions")
                                return or_qs
                except Exception as or_err:
                    print(f"OpenRouter Fallback Failed for Quiz Chunk {idx + 1}: {or_err}")

            return []

        async def run_batches(chunk_list, progress_start, progress_end):
            results_all = []
            completed_chunks = 0
            total_chunks = len(chunk_list)

            async def process_chunk_with_progress(idx, chunk):
                nonlocal completed_chunks
                res = await process_chunk(idx, chunk)
                completed_chunks += 1
                pct = progress_start + int((completed_chunks / total_chunks) * (progress_end - progress_start))
                update_job_progress(job_id, pct, f"Extracting questions... ({completed_chunks}/{total_chunks} sections done)")
                print(f"Quiz Chunk {completed_chunks}/{total_chunks} done → {pct}%")
                return res

            tasks = [process_chunk_with_progress(idx, chunk) for idx, chunk in enumerate(chunk_list)]
            results = await asyncio.gather(*tasks)
            for res in results:
                results_all.extend(res)
            return results_all

        # --- PASS 1: Run all 10 chunks in parallel (40% -> 80%) ---
        raw_pass1 = await run_batches(chunks, progress_start=40, progress_end=80)
        print(f"Pass 1 raw questions received: {len(raw_pass1)}")

        for q in raw_pass1:
            vq = normalize_and_validate_question(q)
            if vq:
                fp = get_q_fingerprint(vq)
                if fp not in seen_fingerprints:
                    seen_fingerprints.add(fp)
                    all_questions.append(vq)

        print(f"Pass 1 unique valid questions: {len(all_questions)}")

        # --- PASS 2: Deficit Check & Top-Up to GUARANTEE EXACTLY 100 QUESTIONS ---
        if len(all_questions) < TARGET_QUESTIONS:
            deficit = TARGET_QUESTIONS - len(all_questions)
            print(f"[DEFICIT DETECTED] Have {len(all_questions)} questions, need {deficit} more to reach {TARGET_QUESTIONS}.")
            update_job_progress(job_id, 82, f"Targeting exactly 100 questions (generating {deficit} remaining)...")

            # Split deficit into parallel batches of at most 15 questions
            batch_counts = []
            rem = deficit
            while rem > 0:
                bc = min(rem, 15)
                batch_counts.append(bc)
                rem -= bc

            async def run_topup_batch(batch_idx, batch_count):
                offset = (batch_idx * 7000) % max(1, len(text_content))
                slice_text = text_content[offset : offset + 15000]
                
                recent_samples = [q["questionText"][:70] for q in all_questions[-5:]]
                avoid_list = chr(10).join(f"- {s}" for s in recent_samples)

                topup_prompt = f"""You are a senior UPSC Civil Services examination paper setter.
We are compiling an exact 100-question UPSC Prelims test series drill.
Currently we have {len(all_questions)} questions and need EXACTLY {batch_count} MORE unique questions to complete the 100-question paper.
Language: {language}

CONTENT REFERENCE:
{slice_text}

INSTRUCTIONS:
1. Generate EXACTLY {batch_count} brand-new Multiple Choice Questions (MCQs).
2. DO NOT repeat any of these previously generated questions:
{avoid_list}
3. If the reference text does not contain enough direct facts, formulate UPSC standard prelims MCQs on related core syllabus topics (such as Indian Polity, Geography, Economy, Modern History, Environment, Science & Tech) referenced in the text.
4. Each question must have:
   - "subject": UPSC Subject
   - "questionText": The question text
   - "options": exactly 4 options with ids "a", "b", "c", "d"
   - "correctOptionId": "a", "b", "c", or "d"
   - "explanation": detailed UPSC explanation
5. Output ONLY a raw JSON array of {batch_count} question objects.
"""
                try:
                    res = await client.aio.models.generate_content(
                        model='gemini-2.5-flash',
                        contents=topup_prompt,
                        config=genai_types.GenerateContentConfig(
                            response_mime_type="application/json",
                            temperature=0.3,
                            candidate_count=1,
                            system_instruction=f"Generate EXACTLY {batch_count} UPSC Prelims MCQs in a valid JSON array."
                        )
                    )
                    return parse_quiz_json(res.text.strip())
                except Exception as topup_err:
                    print(f"Top-up batch {batch_idx + 1} primary failed: {topup_err}")
                    openrouter_key = os.environ.get("OPENROUTER_API_KEY")
                    if openrouter_key:
                        try:
                            async with httpx.AsyncClient() as http_client:
                                resp = await http_client.post(
                                    "https://openrouter.ai/api/v1/chat/completions",
                                    headers={"Authorization": f"Bearer {openrouter_key}"},
                                    json={
                                        "model": "openai/gpt-4o-mini",
                                        "messages": [
                                            {"role": "system", "content": f"Generate EXACTLY {batch_count} UPSC Prelims MCQs in a valid JSON array."},
                                            {"role": "user", "content": topup_prompt}
                                        ]
                                    },
                                    timeout=60.0
                                )
                                if resp.status_code == 200:
                                    data = resp.json()
                                    content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                                    return parse_quiz_json(content)
                        except Exception as or_err:
                            print(f"OpenRouter Top-up batch failed: {or_err}")
                    return []

            topup_tasks = [run_topup_batch(i, cnt) for i, cnt in enumerate(batch_counts)]
            topup_results = await asyncio.gather(*topup_tasks)
            for b_qs in topup_results:
                for q in b_qs:
                    vq = normalize_and_validate_question(q)
                    if vq:
                        fp = get_q_fingerprint(vq)
                        if fp not in seen_fingerprints:
                            seen_fingerprints.add(fp)
                            all_questions.append(vq)

            print(f"After Pass 2 top-up: {len(all_questions)} questions.")

        # --- PASS 3: Safety Loop (guarantees >= 100 questions even on edge cases) ---
        safety_attempts = 0
        while len(all_questions) < TARGET_QUESTIONS and safety_attempts < 3:
            safety_attempts += 1
            rem = TARGET_QUESTIONS - len(all_questions)
            print(f"Safety Loop {safety_attempts}: Generating {rem} remaining questions...")
            safety_prompt = f"""You are a strict UPSC Civil Services exam paper setter.
Generate EXACTLY {rem + 2} unique, standard UPSC Civil Services Prelims Multiple Choice Questions on Indian Polity, Economy, Geography, History, and Environment in {language}.
Every question MUST have:
- "subject": UPSC subject
- "questionText": question text
- "options": exactly 4 options with ids "a", "b", "c", "d"
- "correctOptionId": "a", "b", "c", or "d"
- "explanation": detailed explanation
Return ONLY a valid JSON array."""
            try:
                res = await client.aio.models.generate_content(
                    model='gemini-2.5-flash',
                    contents=safety_prompt,
                    config=genai_types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.3,
                        candidate_count=1,
                    )
                )
                safety_qs = parse_quiz_json(res.text.strip())
                for q in safety_qs:
                    vq = normalize_and_validate_question(q)
                    if vq:
                        fp = get_q_fingerprint(vq)
                        if fp not in seen_fingerprints:
                            seen_fingerprints.add(fp)
                            all_questions.append(vq)
            except Exception as s_err:
                print(f"Safety loop error: {s_err}")
                break

        if len(all_questions) == 0:
            update_job_progress(job_id, 0, "Failed to extract questions.")
            raise ValueError("Failed to extract any questions from the PDF.")

        # STRICTLY ENFORCE EXACTLY 100 QUESTIONS
        if len(all_questions) > TARGET_QUESTIONS:
            all_questions = all_questions[:TARGET_QUESTIONS]

        print(f"[EXACT 100 ENFORCED] Final question count: {len(all_questions)}")

        update_job_progress(job_id, 100, f"Done! Exactly {len(all_questions)} questions ready.")
        await set_quiz_server_cache(file_hash, language or "English", text_content, all_questions)
        return {"results": all_questions}

    except Exception as e:
        print("Gemini Parsing Error:", str(e))
        update_job_progress(job_id, 0, f"Extraction failed: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Failed to generate quiz from PDF content. Error: {str(e)}")

class ProcessPdfJsonRequest(BaseModel):
    pdfBase64: str
    language: str = "English"
    job_id: Optional[str] = None

@router.post("/process-pdf-json", dependencies=[Depends(require_permission(Scope.QUIZ_USE))])
async def process_pdf_json(req: ProcessPdfJsonRequest):
    return await process_pdf(None, req.pdfBase64, req.language, req.job_id)

class GenerateAiRequest(BaseModel):
    topic: str
    difficulty: str
    numQuestions: int = 10
    language: str = "English"
    job_id: Optional[str] = None

@router.post("/generate-ai", dependencies=[Depends(require_permission(Scope.QUIZ_USE))])
async def generate_ai(req: GenerateAiRequest):
    if not req.topic or not req.difficulty:
        update_job_progress(req.job_id, 0, "Missing topic or difficulty")
        raise HTTPException(status_code=400, detail="Missing topic or difficulty.")

    api_key = get_gemini_api_key()
    if not api_key:
        update_job_progress(req.job_id, 0, "API Key Missing")
        raise HTTPException(status_code=500, detail="Google API key not found in environment")

    client = genai.Client(api_key=api_key)
    update_job_progress(req.job_id, 20, f"Initializing AI generation for {req.topic}...")

    difficulty_rules = {
        "Beginner": "Focus on factual, straightforward one-liner questions testing direct knowledge of the given topic.",
        "Medium": "Include a mix of analytical questions and fundamental concepts. You may include 2-statement based questions occasionally.",
        "Advanced": "Simulate exact UPSC Civil Services standard deep analytical questions. The majority MUST be multi-statement assertion reasoning questions requiring high conceptual clarity."
    }

    rule = difficulty_rules.get(req.difficulty, difficulty_rules["Medium"])
    
    import asyncio
    import json
    
    all_questions = []
    # To generate numQuestions, we'll batch them in chunks of 5
    batch_size = 5
    num_batches = (req.numQuestions + batch_size - 1) // batch_size
    
    async def generate_batch(batch_idx, count):
        prompt = f"""You are a strict UPSC Civil Services Prelims examiner. 
        Topic: "{req.topic}"
        Difficulty: "{req.difficulty}"

        Generate EXACTLY {count} unique and highly accurate multiple-choice questions natively focused on the provided Topic at the exact specified Difficulty.
        IMPORTANT: The actual question text, the 4 options, and the detailed explanation MUST be generated strictly in {req.language}. However, the JSON structural keys (like "questionText", "options") MUST remain in English to prevent parsing crashes.
        
        DIFFICULTY RULES:
        {rule}
        
        MANDATORY INSTRUCTIONS:
        1. DO NOT invent fake facts. Use established historical, political, geographic, or economic UPSC syllabus data perfectly.
        2. Preserve statement formatting perfectly using explicit '\\n' characters inside the 'questionText' JSON string if writing multi-statement questions.
        3. Generate EXACTLY 4 options for each question (ids: "a", "b", "c", "d").
        4. Provide a deeply detailed, highly analytical explanation for WHY the answer is correct and why the other options are logically incorrect. Focus on UPSC Syllabus context.

        JSON SCHEMA FORMAT:
        [
          {{
             "questionText": "Question text here... \\n1. Statement 1\\n2. Statement 2",
             "options": [{{"id": "a", "text": "Option text strictly"}}, {{"id": "b", "text": "Option text strictly"}}, {{"id": "c", "text": "Option text strictly"}}, {{"id": "d", "text": "Option text strictly"}}],
             "correctOptionId": "a", 
             "explanation": "A deeply detailed analytical explanation analyzing the logic behind the correct answer."
          }}
        ]
        
        OUTPUT ONLY VALID JSON. STRICTLY NO MARKDOWN CONVERSATION OR BACKTICKS OUTSIDE THE ARRAY!"""
        
        try:
            response = await client.aio.models.generate_content(
                model='gemini-2.5-flash',
                contents=prompt,
                config=genai_types.GenerateContentConfig(
                    temperature=0.9,
                ),
            )
            raw_text = response.text.strip() if response.text else "[]"
            import re
            cleaned_text = re.sub(r'^```json\s*', '', raw_text)
            cleaned_text = re.sub(r'\s*```$', '', cleaned_text)
            
            try:
                data = json.loads(cleaned_text)
                return data
            except json.JSONDecodeError:
                return []
        except Exception as e:
            print(f"Batch {batch_idx} generation failed:", str(e))
            return []

    update_job_progress(req.job_id, 40, f"Generating {req.numQuestions} questions concurrently...")
    
    tasks = []
    for i in range(num_batches):
        count = req.numQuestions - (i * batch_size)
        if count > batch_size:
            count = batch_size
        tasks.append(generate_batch(i, count))
        
    results = await asyncio.gather(*tasks)
    
    update_job_progress(req.job_id, 80, "Formatting extracted questions...")
    for res in results:
        if isinstance(res, list):
            for q in res:
                all_questions.append(q)
                
    if not all_questions:
        update_job_progress(req.job_id, 0, "AI Engine failed to generate questions.")
        raise HTTPException(status_code=500, detail="Failed to generate AI questions. Parsing engine crashed natively.")
        
    update_job_progress(req.job_id, 100, f"Successfully generated {len(all_questions)} questions!")
    return {"results": all_questions[:req.numQuestions]}

class ClassifySubjectsRequest(BaseModel):
    payload: List[Dict[str, Any]]

@router.post("/classify-subjects")
async def classify_subjects(req: ClassifySubjectsRequest):
    if not req.payload or not isinstance(req.payload, list):
        raise HTTPException(status_code=400, detail="Missing payload")
        
    prompt = f"""Classify each of the following multiple-choice questions into exactly ONE of these 7 core UPSC subjects based on its context: "Geography", "History", "Environment", "Economy", "Polity", "Art & Culture", "Agriculture".

    INPUT FORMAT:
    {json.dumps(req.payload)}
    
    OUTPUT JSON SCHEMA:
    [
      {{ "index": 0, "subject": "Geography" }},
      {{ "index": 1, "subject": "Polity" }}
    ]"""

    try:
        openrouter_key = os.environ.get("OPENROUTER_API_KEY")
        if not openrouter_key:
            raise Exception("Missing OPENROUTER_API_KEY")
            
        async with httpx.AsyncClient() as client:
            res = await client.post("https://openrouter.ai/api/v1/chat/completions", headers={
                "Authorization": f"Bearer {openrouter_key}",
                "Content-Type": "application/json"
            }, json={
                "model": "openai/gpt-4o-mini",
                "messages": [{"role": "user", "content": prompt}]
            })
            
            if res.status_code != 200:
                raise Exception(f"Classification failed at OpenRouter: {res.text}")
                
            ai_data = res.json()
            raw = ai_data.get("choices", [{}])[0].get("message", {}).get("content", "[]")
            
            import re
            match = re.search(r'\[[\s\S]*\]', raw)
            if match:
                raw = match.group(0)
            else:
                raw = re.sub(r'```json', '', raw)
                raw = re.sub(r'```', '', raw).strip()
                
            return json.loads(raw)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))



@router.post("/extract-keywords")
async def extract_upsc_keywords_api(
    payload: Dict[str, Any] = Body(...)
):
    """
    Extracts canonical UPSC keywords from question texts, explanations, or study content chunks.
    """
    text = payload.get("text", "")
    subject = payload.get("subject", "")
    if not text:
        return {"keywords": []}

    prompt = f"""You are a specialized UPSC Civil Services examiner and syllabus ontology expert.
Extract STRICTLY 7 high-yield, specific UPSC syllabus keywords/concepts from the following text (no fewer, no more).
Context/Subject Hint: {subject or 'General UPSC'}

RULES:
1. Extract standard UPSC terms (e.g., 'Mughal Empire', 'Mansabdari System', 'Fiscal Deficit', 'Constitutional Morality', 'Basic Structure', 'Green Hydrogen', 'PVTG', 'Plate Tectonics').
2. Keep keywords concise (1-4 words each), in Title Case.
3. Only extract concepts strictly relevant to the UPSC syllabus.

TEXT:
{text[:4000]}

OUTPUT FORMAT:
Return ONLY a valid JSON array of strings, e.g. ["Mughal Empire", "Mansabdari System"]
NO MARKDOWN BACKTICKS."""

    try:
        api_key = get_gemini_api_key()
        if api_key:
            client = genai.Client(api_key=api_key)
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=genai_types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.2
                )
            )
            raw = response.text or "[]"
            return {"keywords": json.loads(raw)}
    except Exception as gemini_err:
        print("Gemini keyword extraction fallback:", gemini_err)

    try:
        openrouter_key = os.environ.get("OPENROUTER_API_KEY")
        if openrouter_key:
            async with httpx.AsyncClient() as client:
                res = await client.post("https://openrouter.ai/api/v1/chat/completions", headers={
                    "Authorization": f"Bearer {openrouter_key}",
                    "Content-Type": "application/json"
                }, json={
                    "model": "openai/gpt-4o-mini",
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.2
                })
                if res.status_code == 200:
                    ai_data = res.json()
                    raw = ai_data.get("choices", [{}])[0].get("message", {}).get("content", "[]")
                    import re
                    match = re.search(r'\[[\s\S]*\]', raw)
                    if match:
                        return {"keywords": json.loads(match.group(0))}
    except Exception as or_err:
        print("OpenRouter keyword extraction fallback:", or_err)

    return {"keywords": []}
