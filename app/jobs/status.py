from typing import Dict

from app.jobs.models import JobStatus

_job_status: Dict[str, JobStatus] = {}


def update(job_id: str, status: JobStatus):

    _job_status[job_id] = status


def get(job_id: str):

    return _job_status.get(job_id)
