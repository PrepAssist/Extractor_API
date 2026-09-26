import os
import io
from pathlib import Path
from dataclasses import asdict
from app.document.builder import build_document
from google import genai
from google.genai import types as genai_types
from app.config import settings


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
                "You are an expert OCR transcription engine. "
                "Your task is to transcribe ALL text from this image comprehensively, completely, and accurately into clean Markdown.\n\n"
                "CRITICAL TRANSCRIPTION RULES:\n"
                "1. Transcribe EVERY single article, column, section, box, and paragraph across the entire image from left to right, top to bottom.\n"
                "2. Do NOT stop after the first article or column. Continue until 100% of all articles, news stories, and features across all columns are fully transcribed.\n"
                "3. Use Markdown headings (e.g. `### Article Title`) to clearly separate distinct articles and sections.\n"
                "4. Do NOT output markdown image tags like `![...](...)` or image placeholders. Only output transcribed textual content.\n"
                "5. Do NOT summarize or omit anything. Output the full verbatim transcription.\n"
                "6. NEVER repeat sentences or enter a repetition loop. Transcribe each paragraph once and immediately move to the next headline or column."
            )
            cfg = get_safe_genai_config(temperature=0.1, max_output_tokens=8192)
            
            # Active Gemini 2.5 series models
            models_to_try = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro"]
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
                    if raw_text and len(raw_text) >= 100:
                        extracted_text = raw_text
                        break
                except Exception as m_err:
                    print(f"[image.py] Vision model {model_name} failed: {m_err}")
                    continue

            if extracted_text.startswith("```markdown"):
                extracted_text = extracted_text[len("```markdown"):].strip()
            if extracted_text.startswith("```"):
                extracted_text = extracted_text[3:].strip()
            if extracted_text.endswith("```"):
                extracted_text = extracted_text[:-3].strip()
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
                                    {"type": "text", "text": "Extract all text from this image comprehensively into clean Markdown across all columns."},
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
                    extracted_text = or_data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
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
