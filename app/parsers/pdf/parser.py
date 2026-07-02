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
        # 3. Process modules
        metadata = extract_metadata(document)
        text = extract_text(document)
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
