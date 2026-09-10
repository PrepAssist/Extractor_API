import unittest
import uuid
from fastapi.testclient import TestClient
from app.main import app
from app.auth.dependencies import get_current_user
from app.auth.models import CurrentUser
from app.auth.scopes import Scope
from app.jobs.repository import JobRepository
from app.jobs import status as job_status_service
from app.documents.repository import DocumentRepository


class TestStatusTrackingAPI(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def setUp(self):
        self.test_job_ids = []
        self.test_doc_ids = []
        app.dependency_overrides.clear()

    def tearDown(self):
        app.dependency_overrides.clear()
        for jid in self.test_job_ids:
            try:
                JobRepository.document(jid).delete()
            except Exception:
                pass
        for did in self.test_doc_ids:
            try:
                DocumentRepository.document(did).delete()
            except Exception:
                pass

    def _set_tenant_user(self, tenant_id: str, uid: str = "test-user", role: str = "student"):
        app.dependency_overrides[get_current_user] = lambda: CurrentUser(
            uid=uid,
            tenant_id=tenant_id,
            email=f"{uid}@example.com",
            name="Test User",
            role=role,
            permissions=[e.value for e in Scope],
            subscription="free"
        )

    def test_completed_job_lookup(self):
        job_id = f"test_job_comp_{uuid.uuid4()}"
        self.test_job_ids.append(job_id)

        JobRepository.create(job_id, {
            "id": job_id,
            "type": "DOCUMENT_EXTRACTION",
            "status": "completed",
            "retry_count": 0,
            "tenant_id": "dev-user",
            "payload": {"document_id": "doc-123", "tenantId": "dev-user"}
        })

        response = self.client.get(
            f"/api/jobs/{job_id}",
            headers={"Authorization": "Bearer development"}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["jobId"], job_id)
        self.assertEqual(data["type"], "DOCUMENT_EXTRACTION")
        self.assertEqual(data["status"], "completed")
        self.assertEqual(data["retryCount"], 0)
        self.assertIn("createdAt", data)
        self.assertIn("updatedAt", data)

    def test_queued_job_lookup(self):
        job_id = f"test_job_queue_{uuid.uuid4()}"
        self.test_job_ids.append(job_id)

        JobRepository.create(job_id, {
            "id": job_id,
            "type": "DOCUMENT_EXTRACTION",
            "status": "queued",
            "retry_count": 0,
            "tenant_id": "dev-user",
            "payload": {"document_id": "doc-456", "tenantId": "dev-user"}
        })

        response = self.client.get(
            f"/api/jobs/{job_id}",
            headers={"Authorization": "Bearer development"}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["jobId"], job_id)
        self.assertEqual(data["status"], "queued")
        self.assertEqual(data["retryCount"], 0)

    def test_failed_job_lookup_with_diagnostics(self):
        job_id = f"test_job_fail_{uuid.uuid4()}"
        self.test_job_ids.append(job_id)

        diag = {
            "document_id": "doc-fail",
            "job_id": job_id,
            "file_type": ".pdf",
            "stage": "processing",
            "error": "Corrupted PDF header",
            "traceback": "Traceback (most recent call last)..."
        }

        JobRepository.create(job_id, {
            "id": job_id,
            "type": "DOCUMENT_EXTRACTION",
            "status": "failed",
            "retry_count": 3,
            "tenant_id": "dev-user",
            "error": "Corrupted PDF header",
            "diagnostic": diag,
            "payload": {"document_id": "doc-fail", "tenantId": "dev-user"}
        })

        response = self.client.get(
            f"/api/jobs/{job_id}",
            headers={"Authorization": "Bearer development"}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["jobId"], job_id)
        self.assertEqual(data["status"], "failed")
        self.assertEqual(data["retryCount"], 3)
        self.assertEqual(data["error"], "Corrupted PDF header")
        self.assertIn("diagnostic", data)
        self.assertEqual(data["diagnostic"]["stage"], "processing")
        self.assertEqual(data["diagnostic"]["file_type"], ".pdf")

    def test_missing_job(self):
        response = self.client.get(
            "/api/jobs/missing-job-uuid-12345",
            headers={"Authorization": "Bearer development"}
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Job not found.")

    def test_job_tenant_isolation(self):
        job_id = f"test_job_tenant_{uuid.uuid4()}"
        self.test_job_ids.append(job_id)

        # Job created for tenant-alpha
        JobRepository.create(job_id, {
            "id": job_id,
            "type": "DOCUMENT_EXTRACTION",
            "status": "completed",
            "tenant_id": "tenant-alpha",
            "payload": {"tenantId": "tenant-alpha"}
        })

        # Request made by user belonging to tenant-beta
        self._set_tenant_user(tenant_id="tenant-beta", uid="beta-user")
        response = self.client.get(f"/api/jobs/{job_id}")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Job not found.")

        # Request made by user belonging to tenant-alpha succeeds
        self._set_tenant_user(tenant_id="tenant-alpha", uid="alpha-user")
        response2 = self.client.get(f"/api/jobs/{job_id}")
        self.assertEqual(response2.status_code, 200)
        self.assertEqual(response2.json()["jobId"], job_id)

    def test_document_status_lookup(self):
        doc_id = f"test_doc_ready_{uuid.uuid4()}"
        self.test_doc_ids.append(doc_id)

        DocumentRepository.create(doc_id, {
            "id": doc_id,
            "status": "ready",
            "stage": "ready",
            "chunks": 8,
            "pages": 2,
            "tenant_id": "dev-user"
        })

        response = self.client.get(
            f"/api/documents/{doc_id}/status",
            headers={"Authorization": "Bearer development"}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["documentId"], doc_id)
        self.assertEqual(data["status"], "ready")
        self.assertEqual(data["stage"], "ready")
        self.assertEqual(data["chunks"], 8)
        self.assertEqual(data["pages"], 2)

    def test_document_status_lookup_failed_with_error(self):
        doc_id = f"test_doc_fail_{uuid.uuid4()}"
        self.test_doc_ids.append(doc_id)

        DocumentRepository.create(doc_id, {
            "id": doc_id,
            "status": "failed",
            "stage": "processing",
            "error": "Failed to parse malformed DOCX archive",
            "chunks": 0,
            "pages": 0,
            "tenant_id": "dev-user"
        })

        response = self.client.get(
            f"/api/documents/{doc_id}/status",
            headers={"Authorization": "Bearer development"}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["documentId"], doc_id)
        self.assertEqual(data["status"], "failed")
        self.assertEqual(data["stage"], "processing")
        self.assertEqual(data["error"], "Failed to parse malformed DOCX archive")

    def test_document_missing(self):
        response = self.client.get(
            "/api/documents/missing-doc-uuid-99999/status",
            headers={"Authorization": "Bearer development"}
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Document not found.")

    def test_document_tenant_isolation(self):
        doc_id = f"test_doc_tenant_{uuid.uuid4()}"
        self.test_doc_ids.append(doc_id)

        # Document created for tenant-alpha
        DocumentRepository.create(doc_id, {
            "id": doc_id,
            "status": "ready",
            "stage": "ready",
            "chunks": 3,
            "pages": 1,
            "tenant_id": "tenant-alpha"
        })

        # Request made by user belonging to tenant-beta
        self._set_tenant_user(tenant_id="tenant-beta", uid="beta-user")
        response = self.client.get(f"/api/documents/{doc_id}/status")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Document not found.")

        # Request made by user belonging to tenant-alpha succeeds
        self._set_tenant_user(tenant_id="tenant-alpha", uid="alpha-user")
        response2 = self.client.get(f"/api/documents/{doc_id}/status")
        self.assertEqual(response2.status_code, 200)
        self.assertEqual(response2.json()["documentId"], doc_id)


if __name__ == "__main__":
    unittest.main()
