import uuid
import mammoth
from pathlib import Path
from dataclasses import asdict
from app.document.builder import build_document

def extract_docx(file_path: str):
    with open(file_path, "rb") as docx_file:
        result = mammoth.extract_raw_text(docx_file)
        text = result.value
    
    document_obj = build_document(
        document_type="docx",
        filename=Path(file_path).name,
        pages=1,
        metadata={},
        plain_text=text,
        markdown=text
    )
    return asdict(document_obj)