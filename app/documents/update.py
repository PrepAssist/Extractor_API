from app.documents.repository import DocumentRepository

def rename_document(
    document_id,
    filename
):
    DocumentRepository.update(
        document_id,
        {
            "filename": filename
        }
    )
