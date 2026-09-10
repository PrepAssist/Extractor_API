import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from app.documents.validators import validate_upload_metadata, validate_file_content
from app.pinecone.uploader import upload_vectors
from app.chunking.pipeline import process as chunk_process
from app.embeddings.pipeline import process as embedding_process
from app.jobs.worker import execute, _running_jobs
from app.jobs.models import Job, JobStatus
from app.jobs import status


class TestProductionSafeguards(unittest.TestCase):

    def test_validation_rejects_empty_file(self):
        with self.assertRaises(ValueError) as ctx:
            validate_upload_metadata("test.pdf", "application/pdf", 0)
        self.assertIn("empty", str(ctx.exception).lower())

    def test_validation_rejects_oversized_file(self):
        with self.assertRaises(ValueError) as ctx:
            validate_upload_metadata("test.pdf", "application/pdf", 101 * 1024 * 1024)
        self.assertIn("100mb", str(ctx.exception).lower())

    def test_validation_rejects_unsupported_extension(self):
        with self.assertRaises(ValueError) as ctx:
            validate_upload_metadata("test.exe", "application/octet-stream", 1024)
        self.assertIn("unsupported", str(ctx.exception).lower())

    def test_validation_catches_corrupted_pdf(self):
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            f.write(b"not a valid pdf content")
            f.flush()
            tmp_path = f.name
        try:
            with self.assertRaises(ValueError) as ctx:
                validate_file_content(tmp_path, ".pdf")
            self.assertIn("corrupted", str(ctx.exception).lower())
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)

    def test_validation_catches_corrupted_docx(self):
        with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as f:
            f.write(b"corrupted docx data")
            f.flush()
            tmp_path = f.name
        try:
            with self.assertRaises(ValueError) as ctx:
                validate_file_content(tmp_path, ".docx")
            self.assertIn("docx", str(ctx.exception).lower())
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)

    def test_validation_catches_corrupted_image(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            f.write(b"fake png header")
            f.flush()
            tmp_path = f.name
        try:
            with self.assertRaises(ValueError) as ctx:
                validate_file_content(tmp_path, ".png")
            self.assertIn("image", str(ctx.exception).lower())
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)

    def test_pinecone_uploader_safe_for_zero_chunks(self):
        # Empty list should succeed without calling Pinecone
        self.assertTrue(upload_vectors([], namespace="demo"))

    def test_pinecone_uploader_deduplicates_vector_ids(self):
        mock_index = MagicMock()
        vectors = [
            ("id-1", [0.1] * 768, {"text": "hello"}),
            ("id-1", [0.2] * 768, {"text": "duplicate hello"}),
            ("id-2", [0.3] * 768, {"text": "world"}),
        ]
        with patch('app.pinecone.uploader.get_index', return_value=mock_index):
            upload_vectors(vectors, namespace="demo")
            mock_index.upsert.assert_called_once()
            called_vectors = mock_index.upsert.call_args[1]["vectors"]
            self.assertEqual(len(called_vectors), 2)
            self.assertEqual([v[0] for v in called_vectors], ["id-1", "id-2"])

    def test_deterministic_chunk_ids(self):
        markdown = "# Section 1\nContent 1\n# Section 2\nContent 2"
        chunks = chunk_process(markdown, "doc_123")
        self.assertTrue(len(chunks) >= 2)
        self.assertEqual(chunks[0]["chunk_id"], "doc_123_chunk_0")
        self.assertEqual(chunks[1]["chunk_id"], "doc_123_chunk_1")


class TestWorkerDuplicatePrevention(unittest.IsolatedAsyncioTestCase):

    async def test_prevents_duplicate_running_and_completed_jobs(self):
        job = Job(
            id="test_dup_job_1",
            type="DOCUMENT_EXTRACTION",
            status=JobStatus.QUEUED,
            payload={}
        )

        # 1. Simulate job is already completed
        status.update("test_dup_job_1", JobStatus.COMPLETED)
        with patch('app.jobs.worker.process_document') as mock_process:
            await execute(job)
            mock_process.assert_not_called()

        # 2. Simulate job is currently running
        _running_jobs.add("test_dup_job_2")
        job2 = Job(
            id="test_dup_job_2",
            type="DOCUMENT_EXTRACTION",
            status=JobStatus.QUEUED,
            payload={}
        )
        with patch('app.jobs.worker.process_document') as mock_process2:
            await execute(job2)
            mock_process2.assert_not_called()
        _running_jobs.discard("test_dup_job_2")


if __name__ == "__main__":
    unittest.main()
