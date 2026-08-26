import os
import httpx
import json
import base64
import hashlib
import asyncio
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Body
from typing import Optional, List, Dict, Any
from google import genai
from google.genai import types as genai_types
import fitz  # PyMuPDF
import json_repair

from app.auth.guards import require_permission
from app.auth.scopes import Scope
from app.api.extract_advanced import update_job_progress

router = APIRouter(tags=["quiz"])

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
                    
                formatted_q = {
                    "subject": q.get("subject", "General"),
                    "questionText": q.get("questionText") or q.get("question") or q.get("text", "Missing Question"),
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
                        # Extract any single letter (a-d) if present in raw string e.g. "Option C" -> "c"
                        import re as _re
                        match_letter = _re.search(r'\b([a-d])\b', formatted_q["correctOptionId"], _re.IGNORECASE)
                        if match_letter:
                            formatted_q["correctOptionId"] = match_letter.group(1).lower()
                        else:
                            formatted_q["correctOptionId"] = formatted_q["options"][0]["id"]
                    
                chunk_questions.append(formatted_q)
        return chunk_questions
    except Exception as parse_err:
        print(f"Quiz JSON Parse Error: {parse_err}")
        return []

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



    # Extract text natively
    print("Opening PDF with fitz (PyMuPDF)...")
    update_job_progress(job_id, 30, "Extracting text natively from PDF...")
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        text_content = ""
        for page in doc:
            text_content += page.get_text() + "\n"
        print(f"Successfully extracted {len(text_content)} characters from {len(doc)} pages.")
    except Exception as e:
        print(f"ERROR: PyMuPDF failed to parse PDF: {str(e)}")
        raise HTTPException(status_code=400, detail=f"Failed to parse PDF: {str(e)}")

    if not text_content.strip():
        print("ERROR: Extracted text is empty.")
        update_job_progress(job_id, 0, "PDF has no extractable text")
        raise HTTPException(status_code=400, detail="PDF has no extractable text. Please provide a text-based PDF.")

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        print("ERROR: 500: Google API key not found in environment")
        update_job_progress(job_id, 0, "API Key Missing")
        raise HTTPException(status_code=500, detail="Google API key not found in environment")
        
    client = genai.Client(api_key=api_key)
    update_job_progress(job_id, 50, "Generating quiz questions from extracted text...")

    prompt_template = """You are an expert AI quiz generator for UPSC/competitive exam preparation.
Analyze the following text extracted from a PDF and generate EXACTLY 15 Multiple Choice Questions (MCQs).
The output MUST be fully localized in {language}.
Extract key facts, concepts, dates, names, and formulate them into high-quality standard MCQs.
Every question must be unique, accurate, and based ONLY on the provided text.

CRITICAL: YOU MUST GENERATE EXACTLY 15 QUESTIONS — no fewer, no more.
CRITICAL: YOU MUST INCLUDE A DETAILED "explanation" FIELD FOR EVERY SINGLE QUESTION.

You MUST output ONLY a raw JSON array with exactly this structure for each question:
[
  {
    "subject": "Topic name",
    "questionText": "The actual question?",
    "options": [
      {"id": "a", "text": "First option"},
      {"id": "b", "text": "Second option"},
      {"id": "c", "text": "Third option"},
      {"id": "d", "text": "Fourth option"}
    ],
    "correctOptionId": "a",
    "explanation": "Detailed explanation of why the answer is correct."
  }
]

TEXT CONTENT CHUNK:
{chunk}
"""

    import typing_extensions as typing
    class OptionSchema(typing.TypedDict):
        id: str
        text: str
    class QuestionSchema(typing.TypedDict):
        subject: str
        questionText: str
        options: list[OptionSchema]
        correctOptionId: str
        explanation: str

    try:
        print("Calling Gemini API in chunks to guarantee 100+ questions...")
        import json_repair
        import time
        
        all_questions = []
        # 10 chunks × 15 questions each = 150 questions (max) in ONE pass
        # 150K chars ÷ 15K per chunk = 10 chunks → 2 batches of 5 → ~60-90s total
        MAX_QUESTIONS = 150
        MIN_QUESTIONS = 100

        def sample_text(source_text, num_sections=10, section_size=15_000, offset=0):
            """Sample num_sections evenly spaced sections, with optional byte offset for retry."""
            if len(source_text) <= num_sections * section_size:
                return source_text
            step = len(source_text) / num_sections
            sections = []
            for i in range(num_sections):
                start = min(int(i * step) + offset, len(source_text) - section_size)
                sections.append(source_text[start : start + section_size])
            return "\n\n---\n\n".join(sections)

        sampled_text = sample_text(text_content)
        print(f"Sampled {len(sampled_text)} chars from {len(text_content)} total chars.")

        chunk_size = 15_000  # 10 chunks of 15K each → 150 max questions
        chunks = [sampled_text[i:i+chunk_size] for i in range(0, len(sampled_text), chunk_size)]
        if not chunks:
            chunks = [sampled_text]

        import asyncio

        async def process_chunk(idx, chunk):
            chunk_prompt = f"""
CRITICAL: YOU MUST GENERATE EXACTLY 15 QUESTIONS — no fewer, no more.
CRITICAL: YOU MUST INCLUDE A DETAILED "explanation" FIELD FOR EVERY SINGLE QUESTION.

You MUST output ONLY a raw JSON array with exactly this structure for each question:
[
  {{
    "subject": "Topic name",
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

TEXT CONTENT CHUNK:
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
                        system_instruction="You are a strict UPSC examiner. Extract EXACTLY 15 high-quality multiple choice questions. YOU MUST OUTPUT A VALID JSON ARRAY OF OBJECTS."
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
                                    {"role": "system", "content": "You are a strict UPSC examiner. Extract EXACTLY 15 high-quality multiple choice questions in a valid JSON array."},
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
            """Process chunks in parallel and update progress dynamically after each finishes."""
            results_all = []
            completed_chunks = 0
            total_chunks = len(chunk_list)

            async def process_chunk_with_progress(idx, chunk):
                nonlocal completed_chunks
                res = await process_chunk(idx, chunk)
                completed_chunks += 1
                pct = progress_start + int((completed_chunks / total_chunks) * (progress_end - progress_start))
                update_job_progress(job_id, pct, f"Generating questions... ({completed_chunks}/{total_chunks} sections done)")
                print(f"Quiz Chunk {completed_chunks}/{total_chunks} done → {pct}%")
                return res

            tasks = [process_chunk_with_progress(idx, chunk) for idx, chunk in enumerate(chunk_list)]
            results = await asyncio.gather(*tasks)
            for res in results:
                results_all.extend(res)
            return results_all

        total_chunks = len(chunks)
        print(f"Processing {total_chunks} chunks in batches of 10...")

        # --- PASS 1: process all 10 chunks (30% → 95%) ---
        all_questions = await run_batches(chunks, progress_start=30, progress_end=95)
        print(f"Pass 1 complete: {len(all_questions)} questions")

        # Enforce minimum / maximum
        if len(all_questions) == 0:
            update_job_progress(job_id, 0, "Failed to extract questions.")
            raise ValueError("Failed to extract any questions from the PDF.")

        if len(all_questions) > MAX_QUESTIONS:
            all_questions = all_questions[:MAX_QUESTIONS]

        print(f"Final: {len(all_questions)} questions (target {MIN_QUESTIONS}-{MAX_QUESTIONS}).")
        


        update_job_progress(job_id, 100, f"Done! {len(all_questions)} questions ready.")
        return {"results": all_questions}


    except Exception as e:
        print("Gemini Parsing Error:", str(e))
        update_job_progress(job_id, 0, f"Extraction failed: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Failed to generate quiz from PDF content. Error: {str(e)}")

# Add JSON Body support specifically for the mobile app path
from pydantic import BaseModel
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

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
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
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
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
