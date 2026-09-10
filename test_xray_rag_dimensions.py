import unittest
from unittest.mock import MagicMock, patch
from app.config.settings import settings
from app.services.retrieval_service import RetrievalService
from app.pinecone.search import search_vectors
from app.pinecone.uploader import upload_vectors

class TestRAGAndXRayValidation(unittest.TestCase):
    def setUp(self):
        self.mock_index = MagicMock()
        
    def test_rag_search_accepts_768_only(self):
        # 1. 768 dimension works
        valid_vector = [0.1] * 768
        with patch('app.pinecone.search.get_index', return_value=self.mock_index):
            try:
                search_vectors(valid_vector, namespace="demo")
            except ValueError:
                self.fail("search_vectors failed unexpectedly with a 768-dimensional vector")
                
        # 2. 3072 dimension fails
        invalid_vector = [0.1] * 3072
        with self.assertRaises(ValueError) as ctx:
            search_vectors(invalid_vector, namespace="demo")
        self.assertIn("Expected 768 dimensions", str(ctx.exception))

    def test_rag_upload_accepts_768_only(self):
        # 1. 768 dimension works
        valid_vectors = [{"id": "1", "values": [0.1] * 768}]
        with patch('app.pinecone.uploader.get_index', return_value=self.mock_index):
            try:
                upload_vectors(valid_vectors, namespace="demo")
            except ValueError:
                self.fail("upload_vectors failed unexpectedly with a 768-dimensional vector")

        # 2. 3072 dimension fails
        invalid_vectors = [{"id": "1", "values": [0.1] * 3072}]
        with self.assertRaises(ValueError) as ctx:
            upload_vectors(invalid_vectors, namespace="demo")
        self.assertIn("Expected 768 dimensions", str(ctx.exception))

    def test_rag_retrieval_service_search_accepts_768_only(self):
        service = RetrievalService()
        service.index = self.mock_index

        # 1. 768 dimension works
        valid_vector = [0.1] * 768
        try:
            service.search(valid_vector, top_k=5)
        except ValueError:
            self.fail("RetrievalService.search failed unexpectedly with a 768-dimensional vector")

        # 2. 3072 dimension fails
        invalid_vector = [0.1] * 3072
        with self.assertRaises(ValueError) as ctx:
            service.search(invalid_vector, top_k=5)
        self.assertIn("Expected 768 dimensions", str(ctx.exception))

    def test_xray_search_accepts_3072_only(self):
        # Setup mock RetrievalService
        service = RetrievalService()
        service.xray_index = self.mock_index

        # 1. 3072 dimension works
        valid_vector = [0.1] * 3072
        try:
            service.search_xray(valid_vector, top_k=5)
        except ValueError:
            self.fail("RetrievalService.search_xray failed unexpectedly with a 3072-dimensional vector")

        # 2. 768 dimension fails
        invalid_vector = [0.1] * 768
        with self.assertRaises(ValueError) as ctx:
            service.search_xray(invalid_vector, top_k=5)
        self.assertIn("Expected 3072 dimensions", str(ctx.exception))

    def test_xray_search_applies_subject_filter(self):
        # Setup mock RetrievalService
        service = RetrievalService()
        service.xray_index = self.mock_index

        valid_vector = [0.1] * 3072
        
        # Test search with subject="Polity"
        service.search_xray(valid_vector, top_k=5, subject="Polity")
        
        # Verify index.query was called with filter={"subject": "polity"}
        self.mock_index.query.assert_called_with(
            vector=valid_vector,
            top_k=5,
            include_metadata=True,
            filter={"subject": "polity"},
            namespace=settings.XRAY_NAMESPACE
        )

if __name__ == '__main__':
    unittest.main()
