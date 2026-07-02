from app.parsers.pdf.parser import extract_pdf
from app.chunking.pipeline import process as chunk_pipeline
from app.embeddings.pipeline import process as embedding_pipeline
from app.pinecone.pipeline import process as pinecone_pipeline
from app.documents.status import update_status
from app.documents.metadata import update_metadata

async def process_document(payload):
    document_id = payload["document_id"]
    local_path = payload["local_path"]
    tenant_id = payload["tenantId"]
    
    # 1. Update Status to PROCESSING
    update_status(document_id, "processing")
    
    # 2. Extract Text based on file extension
    from pathlib import Path
    ext = Path(local_path).suffix.lower()
    
    if ext == ".pdf":
        document = extract_pdf(local_path)
    elif ext in [".txt", ".md"]:
        from app.parsers.txt import extract_txt
        document = extract_txt(local_path)
    elif ext in [".doc", ".docx"]:
        from app.parsers.docx import extract_docx
        document = extract_docx(local_path)
    elif ext in [".png", ".jpg", ".jpeg", ".webp"]:
        from app.parsers.image import extract_image
        document = extract_image(local_path)
    else:
        raise ValueError(f"Unsupported file extension for extraction: {ext}")
    
    # 3. Update Status to INDEXING
    update_status(document_id, "indexing")
    
    # 4. Chunking
    chunks = chunk_pipeline(document.get("markdown", ""), document_id)
    
    # 5. Embeddings
    embeddings = embedding_pipeline(chunks)
    
    # 6. Tenant Context Restoration
    from app.tenancy.context import set_context
    from app.tenancy.models import TenantContext
    set_context(TenantContext(
        tenant_id=tenant_id,
        user_id=payload["userId"],
        role="system",
        namespace=f"tenant-{tenant_id}"
    ))
    
    # 7. Pinecone Upsert
    from app.tenancy.pinecone import namespace
    pinecone_pipeline(
        embeddings,
        namespace=namespace()
    )
    
    # 8. Update Metadata and Status to READY
    update_metadata(document_id, pages=1, chunks=len(chunks))
    update_status(document_id, "ready")
    
    return True
