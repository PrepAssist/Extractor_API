from app.firebase.firestore import db
from app.firebase.collections import DOCUMENTS

class DocumentRepository:
    @staticmethod
    def collection():
        return db.collection(DOCUMENTS)

    @staticmethod
    def document(doc_id):
        return DocumentRepository.collection().document(doc_id)

    @staticmethod
    def create(doc_id, data):
        DocumentRepository.document(doc_id).set(data)

    @staticmethod
    def update(doc_id, data):
        DocumentRepository.document(doc_id).set(data, merge=True)

    @staticmethod
    def delete(doc_id):
        DocumentRepository.document(doc_id).delete()

    @staticmethod
    def get(doc_id):
        doc = DocumentRepository.document(doc_id).get()
        if doc.exists:
            return doc.to_dict()
        return None
