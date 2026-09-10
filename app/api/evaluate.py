from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import os
import json
import re
from google import genai
from google.genai import types

from app.auth.guards import require_permission
from app.auth.scopes import Scope
from app.api.extract_advanced import update_job_progress
from datetime import datetime
from app.config.settings import settings
import httpx

router = APIRouter(tags=["evaluate"])

class EvaluateRequest(BaseModel):
    imageBase64: Optional[str] = None
    answerText: Optional[str] = None
    questionContext: str = "General Essay/Answer"
    wordLimit: int = 250
    includeNotes: bool = False
    includeCurrentAffairs: bool = False
    jobId: Optional[str] = None

@router.post("/evaluate", dependencies=[Depends(require_permission(Scope.EVALUATE_USE))])
async def evaluate_mains(req: EvaluateRequest):
    if not req.imageBase64 and not req.answerText:
        raise HTTPException(status_code=400, detail="No answer provided")



    api_key = settings.OPENROUTER_API_KEY or os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        update_job_progress(req.jobId, 0, "API key missing")
        raise HTTPException(status_code=500, detail="OpenRouter API key not found in environment")
        
    update_job_progress(req.jobId, 25, "Preparing AI examiner context...")
    headers = {"Authorization": f"Bearer {api_key}"}

    ragConfiguration = ""
    if req.includeNotes:
        ragConfiguration += "\n- STRICTLY verify if the answer reflects deep, personalized subject-matter knowledge found in standard UPSC vault notes."
    if req.includeCurrentAffairs:
        ragConfiguration += "\n- STRICTLY evaluate the inclusion of contemporary events, metrics, and Current Affairs related precisely to the topic over the past 12 months."

    answer_text_section = f'**Essay Answer Text:**\n{req.answerText}\n' if req.answerText else ''
    
    base_prompt = f"""You are an expert UPSC essay examiner with 20+ years of experience.
{'First, carefully TRANSCRIBE the handwritten essay in the image.' if req.imageBase64 else ''}
Evaluate the essay written for UPSC Mains examination based on the {'transcribed text' if req.imageBase64 else 'provided text'}.

**Question Context / Topic:** {req.questionContext or "General Essay/Answer"}
**Target Word Limit:** {req.wordLimit} words. Please penalize in the detailed feedback if the answer significantly exceeds or falls short of this limit.

{answer_text_section}
**IMPORTANT RAG / METRIC EVALUATION CONSTRAINTS:**{ragConfiguration}

Please provide a comprehensive evaluation in the following JSON format (respond ONLY with valid JSON, no markdown or extra text):

{{
  "ocrText": "<FULL_TRANSCRIPTION_OF_THE_ESSAY>",
  "score": <number between 0-100>,
  "examinerRemark": "<overall assessment in 2-3 sentences>",
  "strengths": ["<strength 1>", "<strength 2>", "<strength 3>"],
  "weaknesses": ["<weakness 1>", "<weakness 2>", "<weakness 3>"],
  "improvementPlan": ["<specific actionable improvement 1>", "<specific improvement 2>"],
  "rewrittenIntro": "<rewrite the introduction paragraph to make it more impactful>",
  "rewrittenConclusion": "<rewrite the conclusion paragraph to make it more powerful>",
  "detailedFeedback": {{
    "content": "<feedback on relevance, depth of analysis, factual accuracy (30%)>",
    "structure": "<feedback on logical flow, intro/body/conclusion (20%)>",
    "language": "<feedback on vocabulary, grammar, clarity (20%)>",
    "arguments": "<feedback on evidence, examples, multi-dimensional approach (20%)>",
    "upscRelevance": "<feedback on alignment with UPSC syllabus and administrative mindset (10%)>"
  }}
}}"""

    contents = [{"type": "text", "text": base_prompt}]

    if req.imageBase64:
        import base64
        update_job_progress(req.jobId, 50, "Processing answer copy for Vision AI...")
        try:
            if "," in req.imageBase64:
                b64_data = req.imageBase64.split(",")[1]
            else:
                b64_data = req.imageBase64
            image_bytes = base64.b64decode(b64_data)
        except Exception as e:
            update_job_progress(req.jobId, 0, f"File decoding failed: {str(e)}")
            raise HTTPException(status_code=400, detail="Invalid base64 file format.")
        
        # Check if the uploaded file is a PDF
        if image_bytes.startswith(b"%PDF"):
            try:
                import pymupdf
                doc = pymupdf.open(stream=image_bytes, filetype="pdf")
                extracted_pages_text = []
                max_pages = min(len(doc), 8)
                for page_num in range(max_pages):
                    page = doc[page_num]
                    txt = page.get_text()
                    if txt.strip():
                        extracted_pages_text.append(f"--- Page {page_num + 1} Text ---\n{txt.strip()}")
                    pix = page.get_pixmap(dpi=150)
                    page_jpeg = pix.tobytes("jpeg")
                    page_b64 = base64.b64encode(page_jpeg).decode("utf-8")
                    contents.append(
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{page_b64}"}}
                    )
                if extracted_pages_text:
                    contents.append({
                        "type": "text",
                        "text": "Extracted text from uploaded PDF:\n" + "\n\n".join(extracted_pages_text)
                    })
            except Exception as pdf_err:
                update_job_progress(req.jobId, 0, f"PDF page conversion failed: {str(pdf_err)}")
                raise HTTPException(status_code=400, detail=f"Failed to process PDF answer sheet: {str(pdf_err)}")
        else:
            # Standard image (PNG / JPEG / WebP)
            contents.append(
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_data}"}}
            )
    else:
        update_job_progress(req.jobId, 50, "Passing text to Assessment Engine...")

    update_job_progress(req.jobId, 75, "AI is evaluating against UPSC metrics...")
    try:
        async with httpx.AsyncClient() as http_client:
            resp = await http_client.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json={
                "model": "openai/gpt-4o-mini",
                "messages": [{"role": "user", "content": contents}]
            }, timeout=120.0)
            
            if resp.status_code != 200:
                 raise Exception(f"OpenRouter Error: {resp.text}")
                 
            response_text = resp.json().get("choices", [{}])[0].get("message", {}).get("content", "")
        
        raw_text = response_text.strip() if response_text else "{}"
        
        # In case the model wrapped it in markdown json block
        cleaned_text = re.sub(r'^```json\s*', '', raw_text)
        cleaned_text = re.sub(r'\s*```$', '', cleaned_text)
        try:
            eval_data = json.loads(cleaned_text)
            update_job_progress(req.jobId, 100, "Evaluation complete!")
            return eval_data
        except json.JSONDecodeError as je:
            update_job_progress(req.jobId, 0, "AI returned invalid response format.")
            raise HTTPException(status_code=500, detail=f"Failed to parse AI evaluation JSON. Raw Output: {cleaned_text}")

    except Exception as e:
        update_job_progress(req.jobId, 0, f"Evaluation execution failed: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Evaluation execution failed: {str(e)}")
