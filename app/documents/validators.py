import os
import zipfile
from pathlib import Path
import fitz

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".docx",
    ".doc",
    ".txt",
    ".md",
    ".png",
    ".jpeg",
    ".jpg",
    ".webp"
}

ALLOWED_TYPES = [
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/msword",
    "text/plain",
    "text/markdown",
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/webp"
]

MAX_SIZE = 100 * 1024 * 1024  # 100MB


def validate_upload_metadata(filename: str, content_type: str, size: int):
    if not filename:
        raise ValueError("Filename is required.")

    ext = Path(filename).suffix.lower()
    if not ext or ext not in ALLOWED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file extension: '{ext}'. Allowed extensions: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
        )

    if content_type not in ALLOWED_TYPES:
        raise ValueError(
            f"Unsupported content type: '{content_type}'. Allowed types: {', '.join(ALLOWED_TYPES)}"
        )

    if size <= 0:
        raise ValueError("File cannot be empty (0 bytes).")

    if size > MAX_SIZE:
        raise ValueError(f"File exceeds maximum allowed size of 100MB ({size} bytes).")

    return True


def validate_file_content(file_path: str, ext: str):
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    size = os.path.getsize(file_path)
    if size <= 0:
        raise ValueError(f"File is empty (0 bytes): {file_path}")

    if size > MAX_SIZE:
        raise ValueError(f"File exceeds maximum allowed size of 100MB: {size} bytes")

    ext = ext.lower()
    if ext == ".pdf":
        try:
            doc = fitz.open(file_path)
            if doc.page_count < 1:
                doc.close()
                raise ValueError("PDF contains 0 pages")
            doc.close()
        except Exception as e:
            raise ValueError(f"Invalid or corrupted PDF file: {e}")
    elif ext in [".docx", ".doc"]:
        if ext == ".docx":
            if not zipfile.is_zipfile(file_path):
                raise ValueError("Invalid or corrupted DOCX file (not a valid zip package)")
            try:
                with zipfile.ZipFile(file_path, "r") as zf:
                    names = zf.namelist()
                    if not any("document.xml" in n or "word/" in n for n in names):
                        raise ValueError("Invalid DOCX file (missing Word document structure)")
                    corrupt = zf.testzip()
                    if corrupt:
                        raise ValueError(f"Corrupted file inside DOCX archive: {corrupt}")
            except Exception as e:
                raise ValueError(f"Corrupted DOCX archive: {e}")
    elif ext in [".png", ".jpg", ".jpeg", ".webp"]:
        try:
            doc = fitz.open(file_path)
            if doc.page_count < 1:
                doc.close()
                raise ValueError("Image container has 0 pages/frames")
            _ = doc[0].get_pixmap()
            doc.close()
        except Exception as e:
            raise ValueError(f"Invalid or corrupted image file: {e}")
    elif ext in [".txt", ".md"]:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                f.read(4096)
        except UnicodeDecodeError:
            try:
                with open(file_path, "r", encoding="latin-1") as f:
                    f.read(4096)
            except Exception as e:
                raise ValueError(f"Invalid or unreadable text file encoding: {e}")

    return True
