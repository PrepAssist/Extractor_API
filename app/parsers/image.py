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
            from app.services.llm_service import _get_genai_client
            client = _get_genai_client() or genai.Client(api_key=api_key)
            GENERAL_OCR_PROMPT = (
                "You are a highly accurate OCR engine. "
                "Your task is to extract ALL text from this image exactly as it appears. "
                "Meticulously preserve the layout, structure, columns, headers, and paragraphs using clean Markdown. "
                "Do not summarize, do not omit anything, and do not add any conversational filler. "
                "If it is a newspaper or multi-column document, ensure articles and paragraphs are logically grouped and ordered. "
                "Just return the extracted markdown text."
            )
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[
                    GENERAL_OCR_PROMPT,
                    genai_types.Part.from_bytes(data=image_bytes, mime_type=mime_type)
                ],
                config=genai_types.GenerateContentConfig(
                    temperature=0.1,
                    thinking_config=genai_types.ThinkingConfig(thinking_budget=0),
                    automatic_function_calling=genai_types.AutomaticFunctionCallingConfig(disable=True)
                )
            )
            extracted_text = response.text.strip() if response.text else ""
            if extracted_text.startswith("```markdown"):
                extracted_text = extracted_text[len("```markdown"):].strip()
            if extracted_text.startswith("```"):
                extracted_text = extracted_text[3:].strip()
            if extracted_text.endswith("```"):
                extracted_text = extracted_text[:-3].strip()
        except Exception as e:
            print(f"[image.py] Gemini Vision extraction failed: {e}")
            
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
