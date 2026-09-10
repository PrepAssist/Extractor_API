from typing import Dict, Optional, Any
from app.jobs.models import JobStatus
from app.jobs.repository import JobRepository

_job_status: Dict[str, JobStatus] = {}
_job_errors: Dict[str, str] = {}
_job_diagnostics: Dict[str, Dict[str, Any]] = {}


def update(
    job_id: str,
    status: JobStatus,
    error: Optional[str] = None,
    diagnostic: Optional[Dict[str, Any]] = None,
    retry_count: Optional[int] = None
):
    _job_status[job_id] = status
    if error is not None:
        _job_errors[job_id] = error
    if diagnostic is not None:
        _job_diagnostics[job_id] = diagnostic

    # Persist durably to Firestore
    data: Dict[str, Any] = {
        "status": status.value if hasattr(status, "value") else str(status)
    }
    if error is not None:
        data["error"] = error
    if diagnostic is not None:
        data["diagnostic"] = diagnostic
    if retry_count is not None:
        data["retry_count"] = retry_count

    JobRepository.update(job_id, data)


def get(job_id: str) -> Optional[JobStatus]:
    # 1. Fast in-memory cache
    if job_id in _job_status:
        return _job_status[job_id]

    # 2. Durable Firestore fallback
    doc = JobRepository.get(job_id)
    if doc and "status" in doc:
        try:
            status_val = JobStatus(doc["status"])
            _job_status[job_id] = status_val
            return status_val
        except ValueError:
            return None
    return None


def get_error(job_id: str) -> Optional[str]:
    if job_id in _job_errors:
        return _job_errors[job_id]

    doc = JobRepository.get(job_id)
    if doc and "error" in doc:
        _job_errors[job_id] = doc["error"]
        return doc["error"]
    return None


def get_diagnostics(job_id: str) -> Optional[Dict[str, Any]]:
    if job_id in _job_diagnostics:
        return _job_diagnostics[job_id]

    doc = JobRepository.get(job_id)
    if doc and "diagnostic" in doc:
        _job_diagnostics[job_id] = doc["diagnostic"]
        return doc["diagnostic"]
    return None
