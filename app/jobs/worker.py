from pathlib import Path
import traceback
from app.jobs.status import update, get as get_job_status
from app.jobs.models import JobStatus
from app.jobs.repository import JobRepository
from app.indexing.worker import process_document
from app.observability.logger import logger
from app.documents.status import update_status

MAX_RETRIES = 3
_running_jobs = set()


def _cleanup_local_file(local_path):
    if local_path:
        try:
            p = Path(local_path)
            if p.exists() and p.is_file():
                p.unlink()
                logger.info(f"Cleaned up temporary local upload: {local_path}")
        except Exception as err:
            logger.warning(f"Failed to clean up temporary file {local_path}: {err}")


async def execute(job):
    if not job or not hasattr(job, "id"):
        return

    # 1. Prevent duplicate concurrent execution of the same job
    if job.id in _running_jobs:
        logger.warning(f"Job {job.id} is already currently executing. Skipping duplicate processing.")
        return

    # 2. Prevent re-execution of already completed jobs
    existing_status = get_job_status(job.id)
    if existing_status == JobStatus.COMPLETED:
        logger.info(f"Job {job.id} is already completed in Firestore. Skipping duplicate execution.")
        return

    _running_jobs.add(job.id)
    current_retries = getattr(job, "retry_count", 0)
    local_path = None
    if isinstance(job.payload, dict):
        local_path = job.payload.get("local_path")

    try:
        if hasattr(job, "status"):
            job.status = JobStatus.RUNNING
        update(
            job.id,
            JobStatus.RUNNING,
            diagnostic={"retry_count": current_retries},
            retry_count=current_retries
        )

        if job.type == "DOCUMENT_EXTRACTION":
            await process_document(job.payload, job_id=job.id)

        if hasattr(job, "status"):
            job.status = JobStatus.COMPLETED
        update(job.id, JobStatus.COMPLETED, retry_count=getattr(job, "retry_count", 0))
        logger.info(f"Job {job.id} completed successfully.")

        # Cleanup temporary local upload file on successful completion
        _cleanup_local_file(local_path)

    except Exception as e:
        error_msg = str(e)
        tb_str = traceback.format_exc()

        stage = getattr(e, "stage", "processing")
        payload = getattr(job, "payload", {}) or {}
        document_id = payload.get("document_id") if isinstance(payload, dict) else None
        file_type = Path(local_path).suffix.lower() if local_path else "unknown"

        diag = getattr(e, "diagnostic", None)
        if not diag or not isinstance(diag, dict):
            diag = {
                "document_id": document_id,
                "job_id": job.id,
                "file_type": file_type,
                "stage": stage,
                "error": error_msg,
                "traceback": tb_str
            }

        diag["retry_count"] = current_retries
        diag["max_retries"] = MAX_RETRIES

        if current_retries < MAX_RETRIES:
            job.retry_count = current_retries + 1
            if hasattr(job, "status"):
                job.status = JobStatus.QUEUED
            logger.warning(
                f"Job {job.id} failed at stage '{stage}' (attempt {job.retry_count}/{MAX_RETRIES}): {error_msg}. Re-queuing for retry..."
            )
            diag["retry_count"] = job.retry_count
            update(
                job.id,
                JobStatus.QUEUED,
                error=error_msg,
                diagnostic=diag,
                retry_count=job.retry_count
            )
            from app.jobs.queue import queue
            await queue.put(job)
        else:
            logger.error(
                f"Job {job.id} failed permanently after {current_retries} retries at stage '{stage}': {error_msg}\n{tb_str}"
            )
            if hasattr(job, "status"):
                job.status = JobStatus.FAILED
            update(
                job.id,
                JobStatus.FAILED,
                error=error_msg,
                diagnostic=diag,
                retry_count=current_retries
            )
            if document_id:
                try:
                    update_status(
                        document_id,
                        "failed",
                        error=error_msg,
                        diagnostic=diag,
                        stage=stage
                    )
                except Exception as doc_err:
                    logger.error(f"Failed to update document {document_id} status to failed: {doc_err}")

            # Clean up temporary local upload file on permanent failure
            _cleanup_local_file(local_path)
    finally:
        _running_jobs.discard(job.id)
