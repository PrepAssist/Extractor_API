import fitz
from langdetect import detect

def detect_language(document: fitz.Document, text: str):
    # Try metadata first
    metadata = document.metadata or {}
    lang = metadata.get("language", "")
    if lang:
        return lang
        
    if text and len(text.strip()) > 10:
        try:
            return detect(text)
        except Exception:
            pass
            
    return "unknown"
