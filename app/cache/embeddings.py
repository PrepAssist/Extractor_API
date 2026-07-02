from app.cache.memory import get, set


def embedding_cache(

    key,

    vector=None

):

    if vector is None:

        return get(key)

    set(key, vector)
