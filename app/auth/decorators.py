from functools import wraps


def audit(action: str):
    def wrapper(func):
        @wraps(func)
        async def inner(*args, **kwargs):
            # TODO: write to audit log service here
            return await func(*args, **kwargs)
        return inner
    return wrapper
