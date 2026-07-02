from enum import Enum

from pydantic import BaseModel

from typing import Dict, Any


class JobStatus(str, Enum):

    QUEUED = "queued"

    RUNNING = "running"

    COMPLETED = "completed"

    FAILED = "failed"


class Job(BaseModel):

    id: str

    type: str

    status: JobStatus

    payload: Dict[str, Any]

    retry_count: int = 0
