import asyncio

from app.jobs.status import update
from app.jobs.models import JobStatus
from app.jobs.repository import JobRepository

queue = asyncio.Queue()


async def publish(job):
    if hasattr(job, "status"):
        job.status = JobStatus.QUEUED

    # Persist job record in Firestore
    if hasattr(job, "id"):
        payload = getattr(job, "payload", {}) or {}
        tenant_id = payload.get("tenantId") or payload.get("tenant_id") if isinstance(payload, dict) else None
        job_data = {
            "id": job.id,
            "type": getattr(job, "type", "DOCUMENT_EXTRACTION"),
            "status": JobStatus.QUEUED.value,
            "payload": payload,
            "retry_count": getattr(job, "retry_count", 0),
            "tenant_id": tenant_id
        }
        JobRepository.create(job.id, job_data)
        update(job.id, JobStatus.QUEUED, retry_count=job_data["retry_count"])

    await queue.put(job)


async def consume():
    return await queue.get()
