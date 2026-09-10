from typing import Optional, Dict, Any
from datetime import datetime, timezone
from app.documents.repository import DocumentRepository

def update_status(
    document_id: str,
    status: str,
    error: Optional[str] = None,
    diagnostic: Optional[Dict[str, Any]] = None,
    stage: Optional[str] = None
):
    data: Dict[str, Any] = {
        "status": status,
        "updated_at": datetime.now(timezone.utc)
    }
    if error is not None:
        data["error"] = str(error)
    if stage is not None:
        data["stage"] = stage
    if diagnostic is not None:
        data["diagnostic"] = diagnostic
    DocumentRepository.update(
        document_id,
        data
    )
