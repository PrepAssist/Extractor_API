from enum import Enum
from pydantic import BaseModel
from datetime import datetime

class DocumentStatus(str, Enum):
    UPLOADING = "uploading"
    PROCESSING = "processing"
    INDEXING = "indexing"
    READY = "ready"
    FAILED = "failed"

class Document(BaseModel):
    id: str
    tenant_id: str
    owner_id: str
    filename: str
    content_type: str
    size: int
    pages: int = 0
    chunks: int = 0
    storage_path: str
    status: DocumentStatus
    created_at: datetime
    updated_at: datetime
