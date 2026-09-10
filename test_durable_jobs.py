import asyncio
import unittest
import uuid
from app.jobs.models import Job, JobStatus
from app.jobs.repository import JobRepository
from app.jobs import status
from app.jobs.queue import publish, queue
from app.jobs.worker import execute
from app.jobs.scheduler import scheduler


class TestDurableJobs(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.test_job_ids = []

    async def asyncTearDown(self):
        # Clean up any test jobs created in Firestore
        for jid in self.test_job_ids:
            try:
                JobRepository.document(jid).delete()
            except Exception:
                pass
        # Drain queue
        while not queue.empty():
            try:
                queue.get_nowait()
            except Exception:
                pass

    async def test_publish_persists_queued_job(self):
        job_id = f"test_pub_{uuid.uuid4()}"
        self.test_job_ids.append(job_id)

        job = Job(
            id=job_id,
            type="DOCUMENT_EXTRACTION",
            status=JobStatus.QUEUED,
            payload={"doc": "test_123"}
        )

        await publish(job)

        # Check in-memory status
        self.assertEqual(status.get(job_id), JobStatus.QUEUED)

        # Check Firestore persistence
        doc = JobRepository.get(job_id)
        self.assertIsNotNone(doc)
        self.assertEqual(doc["id"], job_id)
        self.assertEqual(doc["status"], "queued")
        self.assertEqual(doc["retry_count"], 0)
        self.assertEqual(doc["payload"], {"doc": "test_123"})
        self.assertIn("created_at", doc)
        self.assertIn("updated_at", doc)

    async def test_status_survives_in_memory_wipe(self):
        job_id = f"test_surv_{uuid.uuid4()}"
        self.test_job_ids.append(job_id)

        status.update(
            job_id,
            JobStatus.COMPLETED,
            diagnostic={"sample_diag": 42},
            retry_count=1
        )

        # Clear in-memory caches to simulate server restart
        status._job_status.clear()
        status._job_errors.clear()
        status._job_diagnostics.clear()

        # Should fall back to Firestore
        restored_status = status.get(job_id)
        restored_diag = status.get_diagnostics(job_id)
        self.assertEqual(restored_status, JobStatus.COMPLETED)
        self.assertEqual(restored_diag, {"sample_diag": 42})

    async def test_scheduler_recovery_of_pending_jobs(self):
        job_id = f"test_rec_{uuid.uuid4()}"
        self.test_job_ids.append(job_id)

        # Create an interrupted running job directly in Firestore
        JobRepository.create(job_id, {
            "id": job_id,
            "type": "DOCUMENT_EXTRACTION",
            "status": "running",
            "payload": {"test_recover": True},
            "retry_count": 1
        })

        # Run scheduler recovery
        await scheduler._recover_pending_jobs()

        # Check that job was re-queued and status reset to queued
        doc = JobRepository.get(job_id)
        self.assertEqual(doc["status"], "queued")

        # Check in-memory queue has the job
        self.assertFalse(queue.empty())
        recovered_job = await queue.get()
        self.assertEqual(recovered_job.id, job_id)
        self.assertEqual(recovered_job.status, JobStatus.QUEUED)
        self.assertEqual(recovered_job.retry_count, 1)

    async def test_retry_increments_count_and_persists_queued(self):
        job_id = f"test_retry_{uuid.uuid4()}"
        self.test_job_ids.append(job_id)

        # A job with invalid payload that causes execute to fail
        job = Job(
            id=job_id,
            type="DOCUMENT_EXTRACTION",
            status=JobStatus.QUEUED,
            payload={"invalid_test": True},
            retry_count=0
        )
        await publish(job)
        consumed = await queue.get()
        await execute(consumed)

        # Should be retried (retry_count = 1, status = QUEUED)
        doc = JobRepository.get(job_id)
        self.assertIsNotNone(doc)
        self.assertEqual(doc["status"], "queued")
        self.assertEqual(doc["retry_count"], 1)
        self.assertIn("error", doc)
        self.assertIn("diagnostic", doc)
        self.assertEqual(status.get(job_id), JobStatus.QUEUED)
        self.assertFalse(queue.empty())

    async def test_permanent_failure_persists_failed(self):
        job_id = f"test_fail_{uuid.uuid4()}"
        self.test_job_ids.append(job_id)

        # Job that already reached MAX_RETRIES (3)
        job = Job(
            id=job_id,
            type="DOCUMENT_EXTRACTION",
            status=JobStatus.QUEUED,
            payload={"invalid_test": True},
            retry_count=3
        )
        await publish(job)
        consumed = await queue.get()
        await execute(consumed)

        # Should fail permanently
        doc = JobRepository.get(job_id)
        self.assertIsNotNone(doc)
        self.assertEqual(doc["status"], "failed")
        self.assertEqual(doc["retry_count"], 3)
        self.assertIn("error", doc)
        self.assertIn("traceback", doc["diagnostic"])
        self.assertEqual(status.get(job_id), JobStatus.FAILED)
        self.assertTrue(queue.empty())


if __name__ == "__main__":
    unittest.main()
