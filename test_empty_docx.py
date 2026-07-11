import mammoth
import io

empty_docx = b"this is not a valid docx"
try:
    mammoth.extract_raw_text(io.BytesIO(empty_docx))
    print("Success")
except Exception as e:
    print(f"Failed gracefully: {e}")
