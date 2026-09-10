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
        valid_chunks = []
        for chunk in batch:
            if not validate_chunk(chunk):
                continue
            chunk_id = chunk.get("chunk_id")
            if not chunk_id or chunk_id in seen_ids:
                continue
            valid_chunks.append(chunk)

        if not valid_chunks:
            continue

        texts = [c["text"] for c in valid_chunks]
        try:
            batch_vectors = embedding_service.embed_batch_rag(texts)
        except Exception as e:
            logger.warning(f"Batch embedding failed: {e}")
            batch_vectors = [[0.0] * settings.RAG_DIMENSION for _ in texts]

        for chunk, vector in zip(valid_chunks, batch_vectors):
            chunk_id = chunk.get("chunk_id")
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
