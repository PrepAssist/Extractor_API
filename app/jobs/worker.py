from app.jobs.status import update
from app.jobs.models import JobStatus
from app.indexing.worker import process_document

async def execute(job):
    try:
        update(job.id, JobStatus.RUNNING)
        
        if job.type == "DOCUMENT_EXTRACTION":
            await process_document(job.payload)
            
        update(job.id, JobStatus.COMPLETED)
    except Exception:
        update(job.id, JobStatus.FAILED)
        raise
