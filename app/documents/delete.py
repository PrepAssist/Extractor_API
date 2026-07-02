from app.documents.repository import DocumentRepository

def delete_document(
    document_id
):
    DocumentRepository.delete(document_id)
