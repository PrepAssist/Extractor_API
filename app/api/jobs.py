from fastapi import APIRouter, Depends, HTTPException
from typing import Optional, Dict, Any

from app.auth.dependencies import get_current_user
from app.auth.guards import require_permission
from app.auth.scopes import Scope
from app.auth.models import CurrentUser
from app.jobs.repository import JobRepository
from app.jobs import status
from app.documents.repository import DocumentRepository

router = APIRouter(prefix="/jobs", tags=["Jobs"])


def _format_datetime(dt):
    if dt is None:
        return None
    if hasattr(dt, "isoformat"):
        return dt.isoformat()
    return str(dt)


@router.get("/{job_id}")
async def get_job(
    job_id: str,
    user: CurrentUser = Depends(require_permission(Scope.DOCUMENT_READ))
):
    doc = JobRepository.get(job_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Job not found.")

    payload = doc.get("payload", {}) or {}
    job_tenant = doc.get("tenant_id") or payload.get("tenantId") or payload.get("tenant_id")

    # If job tenant was not explicitly stored on job, cross-check document's tenant
    if not job_tenant and isinstance(payload, dict) and "document_id" in payload:
        doc_rec = DocumentRepository.get(payload["document_id"])
        if doc_rec:
            job_tenant = doc_rec.get("tenant_id")

    # Tenant isolation guard: never expose another tenant's job
    if job_tenant and job_tenant != user.tenant_id and user.role != "admin":
        raise HTTPException(status_code=404, detail="Job not found.")

    current_status = status.get(job_id)
    status_str = current_status.value if current_status else doc.get("status", "queued")

    res: Dict[str, Any] = {
        "jobId": doc.get("id", job_id),
        "type": doc.get("type", "DOCUMENT_EXTRACTION"),
        "status": status_str,
        "retryCount": doc.get("retry_count", 0),
        "createdAt": _format_datetime(doc.get("created_at")),
        "updatedAt": _format_datetime(doc.get("updated_at")),
    }

    err = status.get_error(job_id) or doc.get("error")
    if err:
        res["error"] = str(err)

    diag = status.get_diagnostics(job_id) or doc.get("diagnostic")
    if diag:
        res["diagnostic"] = diag

    return res
