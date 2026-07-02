import uuid
from datetime import datetime

from app.documents.repository import DocumentRepository
from app.documents.models import DocumentStatus

class DocumentService:
    @staticmethod
    def create(user, filename, content_type, size, storage_path):
        document_id = str(uuid.uuid4())
        now = datetime.utcnow()
        
        DocumentRepository.create(
            document_id,
            {
                "id": document_id,
                "tenant_id": user.tenant_id,
                "owner_id": user.uid,
                "filename": filename,
                "content_type": content_type,
                "size": size,
                "pages": 0,
                "chunks": 0,
                "storage_path": storage_path,
                "status": DocumentStatus.UPLOADING.value,
                "created_at": now,
                "updated_at": now
            }
        )
        return document_id
