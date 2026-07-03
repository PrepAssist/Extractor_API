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

router = APIRouter(tags=["evaluate"])

class EvaluateRequest(BaseModel):
    imageBase64: Optional[str] = None
    answerText: Optional[str] = None
    questionContext: str = "General Essay/Answer"
    wordLimit: int = 250
    includeNotes: bool = False
    includeCurrentAffairs: bool = False

@router.post("/evaluate", dependencies=[Depends(require_permission(Scope.EVALUATE_USE))])
async def evaluate_mains(req: EvaluateRequest):
    if not req.imageBase64 and not req.answerText:
        raise HTTPException(status_code=400, detail="No answer provided")



    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="Google API key not found in environment")
        
    client = genai.Client(api_key=api_key)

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

    contents = [base_prompt]

    if req.imageBase64:
        import base64
        base64_data = req.imageBase64
        mime_type = "image/jpeg"
        
        match = re.match(r'^data:(image/[a-zA-Z+]+);base64,(.+)$', req.imageBase64)
        if match:
            mime_type = match.group(1)
            base64_data = match.group(2)
        elif ";base64," in req.imageBase64:
            parts = req.imageBase64.split(";base64,")
            mime_type = parts[0].split(":")[1]
            base64_data = parts[1]
            
        image_bytes = base64.b64decode(base64_data)
        
        contents.append(
            types.Part.from_bytes(
                data=image_bytes,
                mime_type=mime_type
            )
        )
        
    try:
        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=contents,
            config=types.GenerateContentConfig(
                response_mime_type="application/json"
            )
        )
        result_text = response.text.strip() if response.text else "{}"
        
        # In case the model wrapped it in markdown json block
        result_text = re.sub(r'^```json\s*', '', result_text)
        result_text = re.sub(r'\s*```$', '', result_text)
        
        return json.loads(result_text)
        
    except Exception as e:
        import logging
        logging.error(f"Evaluation Error: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to evaluate the answer.")
