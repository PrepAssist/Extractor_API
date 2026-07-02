from app.documents.repository import DocumentRepository

def update_status(
    document_id,
    status
):
    DocumentRepository.update(
        document_id,
        {
            "status": status
        }
    )
