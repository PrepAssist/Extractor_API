from app.documents.repository import DocumentRepository

def get_document(
    document_id
):
    return DocumentRepository.get(document_id)
