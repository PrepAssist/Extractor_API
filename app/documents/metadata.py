from app.documents.repository import DocumentRepository

def update_metadata(
    document_id,
    pages,
    chunks
):
    DocumentRepository.update(
        document_id,
        {
            "pages": pages,
            "chunks": chunks
        }
    )
