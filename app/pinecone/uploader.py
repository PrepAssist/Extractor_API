from app.pinecone.client import get_index
from app.config.settings import settings


def upload_vectors(vectors, namespace):
    if not vectors:
        return True

    cleaned_vectors = []
    seen_ids = set()

    for v in vectors:
        if isinstance(v, tuple):
            vid = v[0] if len(v) > 0 else None
            val = v[1] if len(v) > 1 else None
            meta = v[2] if len(v) > 2 else {}
        elif isinstance(v, dict):
            vid = v.get("id")
            val = v.get("values") or v.get("vector")
            meta = v.get("metadata", {})
        else:
            continue

        if not vid or vid in seen_ids:
            continue

        if not val or not isinstance(val, (list, tuple)):
            continue

        if len(val) != settings.RAG_DIMENSION:
            raise ValueError(
                f"Expected {settings.RAG_DIMENSION} dimensions for RAG upload vector, got {len(val)}"
            )

        seen_ids.add(vid)
        if isinstance(v, tuple):
            cleaned_vectors.append((vid, val, meta))
        else:
            cleaned_vectors.append(v)

    if not cleaned_vectors:
        return True

    index = get_index()
    index.upsert(
        vectors=cleaned_vectors,
        namespace=namespace
    )

    return True
