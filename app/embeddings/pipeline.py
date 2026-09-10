from app.services.embedding_service import embedding_service
from app.embeddings.batch import create_batches
from app.embeddings.validator import validate_chunk
from app.observability.logger import logger
from app.config.settings import settings


def process(chunks):
    if not chunks:
        return []

    vectors = []
    seen_ids = set()
    batches = create_batches(chunks)

    for batch in batches:
        for chunk in batch:
            if not validate_chunk(chunk):
                continue

            chunk_id = chunk.get("chunk_id")
            if not chunk_id or chunk_id in seen_ids:
                continue

            try:
                vector = embedding_service.embed_rag(chunk["text"])
            except Exception as e:
                logger.warning(f"Embedding failed for chunk {chunk_id}: {e}")
                continue

            # Validate vector dimensions and non-empty
            if not vector or not isinstance(vector, (list, tuple)):
                logger.warning(f"Invalid embedding returned for chunk {chunk_id}, skipping.")
                continue

            # Skip all-zero vectors (from fallback)
            if all(v == 0.0 for v in vector):
                logger.warning(f"Zero-vector fallback returned for chunk {chunk_id}, skipping.")
                continue

            seen_ids.add(chunk_id)
            vectors.append({
                "id": chunk_id,
                "document_id": chunk["document_id"],
                "text": chunk["text"],
                "vector": vector,
                "metadata": {
                    "heading": chunk.get("heading", ""),
                    "page": chunk.get("page", 0),
                    "tokens": chunk.get("token_count", 0)
                }
            })

    return vectors
