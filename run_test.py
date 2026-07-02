import asyncio
from app.api.quiz import process_pdf_json, ProcessPdfJsonRequest
import base64
import fitz

async def main():
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 50), "Current Affairs 2024: The capital of France is Paris. The capital of Japan is Tokyo.")
    doc.save("test.pdf")
    doc.close()
    
    with open("test.pdf", "rb") as f:
        pdfBase64 = base64.b64encode(f.read()).decode()
        
    req = ProcessPdfJsonRequest(pdfBase64=pdfBase64, language="English")
    try:
        res = await process_pdf_json(req)
        print(res)
    except Exception as e:
        print("ERROR:", e)

asyncio.run(main())
