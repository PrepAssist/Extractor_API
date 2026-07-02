import time

requests = {}


def allow(user, limit=100):

    now = int(time.time())

    bucket = requests.setdefault(user, [])

    bucket[:] = [t for t in bucket if now - t < 60]

    if len(bucket) >= limit:

        return False

    bucket.append(now)

    return True
