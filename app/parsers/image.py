import re
import os
import io
from pathlib import Path
from dataclasses import asdict
from app.document.builder import build_document
from google import genai
from google.genai import types as genai_types
from app.config import settings


def clean_ocr_hallucinations(text: str) -> str:
    """Detect and remove autoregressive repetition loops, duplicated sentences/paragraphs, and cutoff artifacts from OCR."""
    if not text:
        return ""

    # Strip code fences if present
    if text.startswith("```markdown"):
        text = text[len("```markdown"):].strip()
    if text.startswith("```"):
        text = text[3:].strip()
    if text.endswith("```"):
        text = text[:-3].strip()

    # Strip conversational OCR preambles
    text = re.sub(r'^(?:#*\s*)?(?:Here(?:\'s|’s|\s+is|\s+are|\s+have\s+been)|Below\s+(?:is|are)|Sure!?|Certainly!?|Transcribed\s+text|Text\s+from\s+(?:the\s+)?image)[^\n]*(?:\n+|$)', '', text, flags=re.IGNORECASE)

    # 1. Clean line-by-line consecutive duplicate lines
    lines = text.split('\n')
    cleaned_lines = []
    last_line = None
    for line in lines:
        stripped = line.strip()
        if stripped and stripped.lower() == (last_line.lower() if last_line else None):
            continue
        cleaned_lines.append(line)
        if stripped:
            last_line = stripped
    text = '\n'.join(cleaned_lines)

    # 2. Cycle / Substring repetition detection
    # If any substring of length 20 to 500 repeats 2+ times consecutively, replace with 1 instance
    for phrase_len in range(500, 20, -1):
        pattern = re.compile(r'(.{' + str(phrase_len) + r'})\1+', re.DOTALL)
        while True:
            match = pattern.search(text)
            if not match:
                break
            rep_block = match.group(0)
            single_instance = match.group(1)
            text = text.replace(rep_block, single_instance)

    # 3. Repeated phrase / sentence loop detection across delimiters
    paragraphs = text.split('\n\n')
    cleaned_paras = []
    for para in paragraphs:
        sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', para) if s.strip()]
        seen_sentences = set()
        kept_sentences = []
        for s in sentences:
            s_norm = re.sub(r'[^a-zA-Z0-9]', '', s.lower())
            if len(s_norm) >= 15:
                if s_norm in seen_sentences:
                    continue
                seen_sentences.add(s_norm)
            kept_sentences.append(s)
        
        para_text = ' '.join(kept_sentences)
        para_text = re.sub(r'\bNo\.\s*Date:', 'Date:', para_text)
        para_text = re.sub(r'\s{2,}', ' ', para_text).strip()
        if para_text:
            cleaned_paras.append(para_text)

    text = '\n\n'.join(cleaned_paras)

    # 4. Remove unclosed / trailing cutoffs at the end of the text (e.g. '**Date', 'Date:', incomplete token cutoffs)
    text = re.sub(r'(\*\*|\#\#|\bDate:?|\bNo\.?|\bRef\.?)[^\n]{0,20}$', '', text).strip()
    if text.count('**') % 2 == 1:
        text = re.sub(r'\*\*[^*]*$', '', text).strip()

    return text.strip()


def extract_image(file_path: str):
    ext = Path(file_path).suffix.lower()
    
    with open(file_path, "rb") as f:
        image_bytes = f.read()
        
    api_key = settings.GEMINI_API_KEY or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    extracted_text = ""
    
    mime_map = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".heic": "image/heic",
        ".heif": "image/heif",
        ".bmp": "image/bmp",
        ".jfif": "image/jpeg",
    }
    mime_type = mime_map.get(ext, "image/jpeg")

    if api_key:
        try:
            from app.services.llm_service import _get_genai_client, get_safe_genai_config
            client = _get_genai_client() or genai.Client(api_key=api_key)
            GENERAL_OCR_PROMPT = (
                "You are an expert OCR transcription engine.\n"
                "Your task is to transcribe all visible text from this image accurately and cleanly into Markdown.\n\n"
                "CRITICAL TRANSCRIPTION RULES:\n"
                "1. Transcribe each visible article, section, column, table, or notice box from top to bottom, left to right.\n"
                "2. Transcribe each paragraph, sentence, and section EXACTLY ONCE.\n"
                "3. Use Markdown headings (e.g. `### Title`) to separate distinct articles or sections.\n"
                "4. Do NOT output markdown image tags like `![...](...)` or image placeholders.\n"
                "5. Do NOT summarize or omit text. Output verbatim transcription.\n"
                "6. STOP IMMEDIATELY once all visible text in the image has been transcribed. NEVER repeat previously transcribed sentences, notices, or paragraphs. NEVER enter an infinite generation loop."
            )
            cfg = get_safe_genai_config(temperature=0.1, max_output_tokens=8192)
            
            # Active Gemini 2.5 series models
            models_to_try = ["gemini-2.5-flash", "gemini-2.5-pro"]
            for model_name in models_to_try:
                try:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=[
                            GENERAL_OCR_PROMPT,
                            genai_types.Part.from_bytes(data=image_bytes, mime_type=mime_type)
                        ],
                        config=cfg
                    )
                    raw_text = response.text.strip() if response and response.text else ""
                    if raw_text and len(raw_text) >= 5:
                        extracted_text = clean_ocr_hallucinations(raw_text)
                        break
                except Exception as m_err:
                    print(f"[image.py] Vision model {model_name} failed: {m_err}")
                    continue

            if extracted_text:
                extracted_text = clean_ocr_hallucinations(extracted_text)
        except Exception as e:
            print(f"[image.py] Gemini Vision extraction failed: {e}")
            
    # OpenRouter Vision Failover if Gemini Vision failed or returned empty
    if not extracted_text or len(extracted_text.strip()) < 5:
        openrouter_key = os.getenv("OPENROUTER_API_KEY") or ""
        if openrouter_key:
            try:
                import base64
                import requests
                b64_img = base64.b64encode(image_bytes).decode("utf-8")
                or_resp = requests.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {openrouter_key}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": "google/gemini-2.5-flash",
                        "messages": [
                            {
                                "role": "user",
                                "content": [
                                    {"type": "text", "text": "Extract all text from this image cleanly into Markdown. Transcribe each section once and stop when complete. Do not repeat text."},
                                    {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64_img}"}}
                                ]
                            }
                        ],
                        "temperature": 0.1
                    },
                    timeout=45
                )
                if or_resp.status_code == 200:
                    or_data = or_resp.json()
                    raw_or_text = or_data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
                    extracted_text = clean_ocr_hallucinations(raw_or_text)
            except Exception as or_err:
                print(f"[image.py] OpenRouter Vision fallback failed: {or_err}")

    if not extracted_text or len(extracted_text.strip()) < 5:
        return {
            "status": "error",
            "message": "No readable text found in this image. Please upload a clear photo or document containing study notes or text."
        }
        
    # Build Document Object
    document_obj = build_document(
        document_type="image",
        filename=Path(file_path).name,
        pages=1,
        metadata={},
        plain_text=extracted_text,
        markdown=extracted_text
    )
    return asdict(document_obj)
