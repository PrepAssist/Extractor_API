import asyncio

from app.jobs.queue import consume, queue
from app.jobs.worker import execute
from app.jobs.repository import JobRepository
from app.jobs.models import Job, JobStatus
from app.jobs.status import update
from app.observability.logger import logger


class Scheduler:

    async def _recover_pending_jobs(self):
        """
        Recovers queued or running jobs from Firestore on scheduler start,
        preventing job loss across server restarts.
        """
        try:
            pending_jobs = JobRepository.get_pending_jobs()
            if not pending_jobs:
                logger.info("No pending jobs to recover from Firestore.")
                return

            logger.info(f"Recovering {len(pending_jobs)} pending/running job(s) from Firestore...")
            for data in pending_jobs:
                job_id = data.get("id")
                if not job_id:
                    continue

                raw_status = data.get("status", "queued")
                try:
                    status_enum = JobStatus(raw_status)
                except ValueError:
                    status_enum = JobStatus.QUEUED

                if status_enum == JobStatus.RUNNING:
                    logger.info(f"Re-queuing interrupted running job {job_id}")
                    status_enum = JobStatus.QUEUED
                    JobRepository.update(job_id, {
                        "status": JobStatus.QUEUED.value,
                        "diagnostic": {"recovery": "Recovered interrupted running job on scheduler restart"}
                    })

                retry_count = data.get("retry_count", 0)
                job = Job(
                    id=job_id,
                    type=data.get("type", "DOCUMENT_EXTRACTION"),
                    status=status_enum,
                    payload=data.get("payload", {}),
                    retry_count=retry_count
                )

                update(job.id, JobStatus.QUEUED, retry_count=retry_count)
                await queue.put(job)
                logger.info(f"Successfully re-enqueued job {job_id} into scheduler queue.")
        except Exception as e:
            logger.error(f"Error recovering pending jobs from Firestore: {e}", exc_info=True)

    async def start(self):

        logger.info("Job Scheduler Started")

        # Recover pending jobs from Firestore
        await self._recover_pending_jobs()

        while True:
            try:
                job = await consume()
                asyncio.create_task(execute(job))
            except asyncio.CancelledError:
                logger.info("Job Scheduler task cancelled, shutting down.")
                raise
            except Exception as e:
                logger.error(f"Unexpected error in Job Scheduler loop: {e}", exc_info=True)


scheduler = Scheduler()

# Later this will become
# Google Pub/Sub Subscriber
# ↓
# Cloud Run Worker
