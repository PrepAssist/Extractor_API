from pathlib import Path
import traceback
from app.parsers.pdf.parser import extract_pdf
from app.chunking.pipeline import process as chunk_pipeline
from app.embeddings.pipeline import process as embedding_pipeline
from app.pinecone.pipeline import process as pinecone_pipeline
from app.documents.status import update_status
from app.documents.metadata import update_metadata
from app.documents.validators import validate_file_content
from app.observability.logger import logger


import asyncio

async def process_document(payload, job_id=None):
    document_id = payload["document_id"]
    local_path = payload["local_path"]
    tenant_id = payload["tenantId"]
    user_id = payload.get("userId", "default")
    ext = Path(local_path).suffix.lower()

    current_stage = "processing"
    try:
        # 1. Update Status to PROCESSING
        update_status(document_id, "processing", stage=current_stage)

        # 2. Validate file integrity and size before expensive parsing/embedding
        validate_file_content(local_path, ext)

        # 3. Extract Text based on file extension
        def _extract():
            if ext == ".pdf":
                return extract_pdf(local_path, skip_ingestion=True)
            elif ext in [".txt", ".md"]:
                from app.parsers.txt import extract_txt
                return extract_txt(local_path)
            elif ext in [".doc", ".docx"]:
                from app.parsers.docx import extract_docx
                return extract_docx(local_path)
            elif ext in [".png", ".jpg", ".jpeg", ".webp"]:
                from app.parsers.image import extract_image
                return extract_image(local_path)
            else:
                raise ValueError(f"Unsupported file extension for extraction: {ext}")

        document = await asyncio.to_thread(_extract)

        # 4. Update Status to INDEXING
        current_stage = "indexing"
        update_status(document_id, "indexing", stage=current_stage)

        # 5. Chunking
        markdown_content = document.get("markdown", "") or document.get("plain_text", "")
        chunks = await asyncio.to_thread(chunk_pipeline, markdown_content, document_id)

        # 6. Embeddings (safe for zero chunks, partial failures)
        embeddings = await asyncio.to_thread(embedding_pipeline, chunks)

        # 7. Tenant Context Restoration
        from app.tenancy.context import set_context
        from app.tenancy.models import TenantContext
        set_context(TenantContext(
            tenant_id=tenant_id,
            user_id=user_id,
            role="system",
            namespace=f"tenant-{tenant_id}"
        ))

        # 8. Pinecone Upsert (idempotent, safe for zero chunks / duplicates)
        from app.tenancy.pinecone import namespace
        await asyncio.to_thread(
            pinecone_pipeline,
            embeddings,
            namespace=namespace()
        )

        # 9. Update Metadata and Status to READY
        pages = document.get("pages", 1) or 1
        update_metadata(document_id, pages=pages, chunks=len(chunks))
        current_stage = "ready"
        update_status(document_id, "ready", stage=current_stage)

        logger.info(f"Document {document_id} successfully indexed with {len(chunks)} chunk(s).")
        return True

    except Exception as e:
        error_msg = str(e)
        tb = traceback.format_exc()
        # Attach stage and diagnostic info to exception so worker can log and persist
        setattr(e, "stage", current_stage)
        setattr(e, "diagnostic", {
            "document_id": document_id,
            "job_id": job_id,
            "file_type": ext,
            "stage": current_stage,
            "error": error_msg,
            "traceback": tb
        })
        raise e
