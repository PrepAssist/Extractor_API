from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel
from app.auth.guards import require_permission
from app.auth.scopes import Scope
from app.workflows.ingest_worker import process_xray_ingest_job

router = APIRouter(tags=["admin"])

class XRayIngestJobRequest(BaseModel):
    jobId: str
    subject: str

@router.post("/xray-ingest-job", dependencies=[Depends(require_permission(Scope.ADMIN))])
async def trigger_xray_ingest_job(req: XRayIngestJobRequest, background_tasks: BackgroundTasks):
    if not req.jobId or not req.subject:
        raise HTTPException(status_code=400, detail="Missing jobId or subject.")
        
    # Queue the background task
    background_tasks.add_task(process_xray_ingest_job, req.jobId, req.subject)
    
    # Return immediately while processing continues in the background
    return {"success": True, "message": f"Job {req.jobId} accepted and running in background."}
