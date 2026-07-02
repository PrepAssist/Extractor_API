from app.cache.redis import client


def get(key):

    return client.get(key)


def set(key, value, ttl=3600):

    client.setex(key, ttl, value)
