from pathlib import Path

from app.parsers.pdf import extract_pdf
from app.parsers.docx import extract_docx
from app.parsers.image import extract_image
from app.parsers.txt import extract_txt


def extract_file(file_path: str, skip_ingestion: bool = False):
    extension = Path(file_path).suffix.lower()

    if extension == ".pdf":
        return extract_pdf(file_path, skip_ingestion=skip_ingestion)

    elif extension == ".docx":
        return extract_docx(file_path)

    elif extension == ".txt":
        return extract_txt(file_path)

    elif extension in [".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp", ".jfif"]:
        return extract_image(file_path)

    return {
        "status": "error",
        "message": "Unsupported file type"
    }