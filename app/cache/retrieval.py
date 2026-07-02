from app.cache.memory import get, set


def retrieval_cache(

    key,

    value=None

):

    if value is None:

        return get(key)

    set(key, value)
