from app.services.embedding_service import embedding_service
from app.embeddings.batch import create_batches
from app.embeddings.validator import validate_chunk


def process(chunks):

    vectors = []

    batches = create_batches(chunks)

    for batch in batches:

        for chunk in batch:

            if not validate_chunk(chunk):
                continue

            vector = embedding_service.embed_rag(chunk["text"])

            vectors.append({

                "id": chunk["chunk_id"],

                "document_id": chunk["document_id"],

                "text": chunk["text"],

                "vector": vector,

                "metadata": {

                    "heading": chunk["heading"],

                    "page": chunk["page"],

                    "tokens": chunk["token_count"]

                }

            })

    return vectors
