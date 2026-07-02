import os
import fitz

def validate_pdf(file_path: str):
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")
    if os.path.getsize(file_path) == 0:
        raise ValueError("File is empty.")
    try:
        # Check if PyMuPDF can open it
        doc = fitz.open(file_path)
        doc.close()
    except Exception as e:
        raise ValueError(f"Invalid or corrupted PDF file: {e}")
    return True
