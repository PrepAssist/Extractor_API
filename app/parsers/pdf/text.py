import fitz

def extract_text(document: fitz.Document):
    text = ""
    for page in document:
        text += page.get_text()
    return text
