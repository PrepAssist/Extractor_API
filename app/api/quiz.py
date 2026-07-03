import os
import json
import base64
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Body
from typing import Optional, List, Dict, Any
from google import genai
from google.genai import types as genai_types
import fitz  # PyMuPDF

from app.auth.guards import require_permission
from app.auth.scopes import Scope
from app.api.extract_advanced import update_job_progress

router = APIRouter(tags=["quiz"])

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

    prompt_template = """You are an expert AI quiz generator.
Analyze the following text extracted from a PDF and generate an array of Multiple Choice Questions (MCQs).
The output MUST be fully localized in {language}.
If there are no clear questions in the text, extract key facts and formulate them into standard MCQs. 
You MUST generate exactly 20 questions from this chunk.

CRITICAL: YOU MUST INCLUDE A DETAILED "explanation" FIELD FOR EVERY SINGLE QUESTION. DO NOT OMIT IT.

You MUST output ONLY a raw JSON array containing exactly this structure for each question:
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
        # Split text into chunks of ~50,000 characters
        chunk_size = 50000
        chunks = [text_content[i:i+chunk_size] for i in range(0, len(text_content), chunk_size)]
        if not chunks:
            chunks = [text_content]
            
        print(f"Total Chunks: {len(chunks)}")
        

        iteration = 0
        import asyncio
        
        while len(all_questions) < 100 and iteration < 8:
            iteration += 1
            print(f"--- Starting Extraction Iteration {iteration} ---")
            
            async def process_chunk(idx, chunk):
                extra_instruction = ""
                if iteration > 1:
                    extra_instruction = "\n\nCRITICAL: You are re-reading this text. You MUST generate 20 COMPLETELY NEW and different questions. Focus on obscure details."
                    
                prompt = prompt_template.replace("{language}", language).replace("{chunk}", chunk) + extra_instruction
                
                raw_schema = {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "subject": {"type": "string"},
                            "questionText": {"type": "string"},
                            "options": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "id": {"type": "string"},
                                        "text": {"type": "string"}
                                    },
                                    "required": ["id", "text"]
                                }
                            },
                            "correctOptionId": {"type": "string"},
                            "explanation": {"type": "string"}
                        },
                        "required": ["subject", "questionText", "options", "correctOptionId", "explanation"]
                    }
                }
                
                try:
                    response = await client.aio.models.generate_content(
                        model='gemini-2.5-flash',
                        contents=prompt,
                        config=genai_types.GenerateContentConfig(
                            response_mime_type="application/json",
                            response_schema=raw_schema,
                            max_output_tokens=8192,
                            safety_settings=[
                                genai_types.SafetySetting(
                                    category="HARM_CATEGORY_HATE_SPEECH",
                                    threshold="BLOCK_NONE",
                                ),
                                genai_types.SafetySetting(
                                    category="HARM_CATEGORY_HARASSMENT",
                                    threshold="BLOCK_NONE",
                                ),
                                genai_types.SafetySetting(
                                    category="HARM_CATEGORY_SEXUALLY_EXPLICIT",
                                    threshold="BLOCK_NONE",
                                ),
                                genai_types.SafetySetting(
                                    category="HARM_CATEGORY_DANGEROUS_CONTENT",
                                    threshold="BLOCK_NONE",
                                ),
                            ]
                        )
                    )
                    
                    raw_results = json_repair.loads(response.text.strip())
                    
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
                                "correctOptionId": str(q.get("correctOptionId") or q.get("correct") or q.get("answer", "a")).strip().lower(),
                                "explanation": q.get("explanation") or q.get("reason", "No explanation provided.")
                            }
                            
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
                                
                                if len(formatted_q["correctOptionId"]) > 1:
                                    for opt in formatted_opts:
                                        if opt["text"].lower().startswith(formatted_q["correctOptionId"][:2]) or formatted_q["correctOptionId"] in opt["text"].lower():
                                            formatted_q["correctOptionId"] = opt["id"]
                                            break
                            
                            if formatted_q["correctOptionId"].endswith(")"):
                                formatted_q["correctOptionId"] = formatted_q["correctOptionId"][0]
                                
                            if len(formatted_q["correctOptionId"]) > 1 and len(formatted_q["options"]) > 0:
                                formatted_q["correctOptionId"] = formatted_q["options"][0]["id"]
                                
                            chunk_questions.append(formatted_q)
                    return chunk_questions
                except Exception as chunk_ex:
                    print(f"Chunk {idx + 1} failed: {chunk_ex}")
                    return []
            
            # Process chunks in batches of 5 concurrently to avoid rate limits while being fast
            batch_size = 5
            for i in range(0, len(chunks), batch_size):
                if len(all_questions) >= 100:
                    break
                
                batch = chunks[i:i+batch_size]
                print(f"Processing chunks {i+1} to {i+len(batch)} concurrently (Iteration {iteration})...")
                
                tasks = [process_chunk(i+idx, chunk) for idx, chunk in enumerate(batch)]
                results = await asyncio.gather(*tasks)
                
                for res in results:
                    all_questions.extend(res)
                    
                print(f"Total questions so far: {len(all_questions)}")
                
                if len(all_questions) >= 100:
                    break
        if len(all_questions) == 0:
            update_job_progress(job_id, 0, "Failed to extract questions.")
            raise ValueError("Failed to extract any questions from the chunks.")
            
        print(f"Successfully generated {len(all_questions)} total questions.")
        
        update_job_progress(job_id, 100, "Quiz extraction complete!")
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
            response = client.models.generate_content(
                model='gemini-2.5-flash',
                contents=prompt,
                config=genai.types.GenerateContentConfig(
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
