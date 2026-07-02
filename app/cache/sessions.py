from app.cache.memory import get, set


def session_cache(

    session,

    value=None

):

    if value is None:

        return get(session)

    set(session, value)
