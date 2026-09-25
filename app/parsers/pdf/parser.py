import uuid
import fitz
from pathlib import Path
from dataclasses import asdict
from .validator import validate_pdf
from .metadata import extract_metadata
from .text import extract_text
from .markdown import extract_markdown
from .language import detect_language
from app.document.builder import build_document
from app.chunking.pipeline import process
from app.embeddings.pipeline import process as embedding_pipeline
from app.pinecone.pipeline import process as pinecone_pipeline
def extract_pdf(file_path: str, skip_ingestion: bool = False):
    # 1. Validate
    validate_pdf(file_path)
    
    # 2. Extract Document
    document = fitz.open(file_path)
    
    try:
        metadata = extract_metadata(document)
        text = extract_text(document)
        
        # Parallel OCR fallback for Scanned/Image-based PDFs
        if len(text.strip()) < 50 and document.page_count > 0:
            try:
                import concurrent.futures
                from google.genai import types as genai_types
                from app.services.llm_service import _get_genai_client
                
                client = _get_genai_client()
                if client:
                    def _ocr_page(page_num):
                        try:
                            page = document.load_page(page_num)
                            pix = page.get_pixmap(dpi=150)
                            img_bytes = pix.tobytes("jpeg")
                            res = client.models.generate_content(
                                model="gemini-2.5-flash",
                                contents=[
                                    "Extract all text from this study page accurately in clean Markdown.",
                                    genai_types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg")
                                ],
                                config=genai_types.GenerateContentConfig(
                                    temperature=0.1,
                                    thinking_config=genai_types.ThinkingConfig(thinking_budget=0),
                                    automatic_function_calling=genai_types.AutomaticFunctionCallingConfig(disable=True)
                                )
                            )
                            return res.text.strip() if res.text else ""
                        except Exception as err:
                            print(f"[extract_pdf] OCR on page {page_num} failed: {err}")
                            return ""

                    max_pages_to_ocr = min(document.page_count, 15)
                    with concurrent.futures.ThreadPoolExecutor(max_workers=min(max_pages_to_ocr, 6)) as pool:
                        page_texts = list(pool.map(_ocr_page, range(max_pages_to_ocr)))
                    text = "\n\n".join(t for t in page_texts if t)
            except Exception as ocr_e:
                print(f"[extract_pdf] Scanned PDF fallback failed: {ocr_e}")

        language = detect_language(document, text)
        markdown_result = {}
        if not skip_ingestion:
            markdown_result = extract_markdown(file_path)
        
        # 4. Build response
        document_obj = build_document(
            document_type="pdf",
            filename=Path(file_path).name,
            pages=document.page_count,
            metadata=metadata,
            plain_text=text,
            markdown=markdown_result.get("markdown", "")
        )
        
        if skip_ingestion:
            return asdict(document_obj)
            
        # 5. Process chunks
        chunks = process(
            markdown_result.get("markdown", ""),
            document_obj.document_id
        )
        document_obj.chunks = chunks[:3]
        # 6. Process embeddings
        vectors = embedding_pipeline(chunks)
        
        # 7. Upsert to Pinecone
        count = pinecone_pipeline(
            vectors,
            namespace="demo"
        )
        
        result = asdict(document_obj)
        result["vectorCount"] = len(vectors)
        result["upsertedCount"] = count
        
        return result
    finally:
        # Always close document to prevent memory leaks
        document.close()
