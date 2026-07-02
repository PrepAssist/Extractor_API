from app.cache.memory import get, set


def document_cache(

    document_id,

    value=None

):

    if value is None:

        return get(document_id)

    set(document_id, value)
