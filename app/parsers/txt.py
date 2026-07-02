import uuid
from pathlib import Path
from dataclasses import asdict
from app.document.builder import build_document

def extract_txt(file_path: str):
    with open(file_path, "r", encoding="utf-8") as f:
        text = f.read()

    document_obj = build_document(
        document_type="txt",
        filename=Path(file_path).name,
        pages=1,
        metadata={},
        plain_text=text,
        markdown=text
    )
    return asdict(document_obj)