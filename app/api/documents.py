from fastapi import APIRouter, Depends, HTTPException
from typing import Optional, Dict, Any

from app.auth.dependencies import get_current_user
from app.auth.guards import require_permission
from app.auth.scopes import Scope
from app.auth.models import CurrentUser
from app.documents.repository import DocumentRepository

router = APIRouter(prefix="/documents", tags=["Documents"])


@router.get("/{document_id}/status")
async def get_document_status(
    document_id: str,
    user: CurrentUser = Depends(require_permission(Scope.DOCUMENT_READ))
):
    doc = DocumentRepository.get(document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    doc_tenant = doc.get("tenant_id")
    # Tenant isolation guard: never expose another tenant's document
    if doc_tenant and doc_tenant != user.tenant_id and user.role != "admin":
        raise HTTPException(status_code=404, detail="Document not found.")

    status_val = doc.get("status", "uploading")
    stage_val = doc.get("stage") or status_val

    res: Dict[str, Any] = {
        "documentId": doc.get("id", document_id),
        "status": status_val,
        "stage": stage_val,
        "chunks": doc.get("chunks", 0),
        "pages": doc.get("pages", 0)
    }

    if doc.get("error"):
        res["error"] = doc["error"]

    return res
