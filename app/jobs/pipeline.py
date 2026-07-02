from app.jobs.queue import publish

from app.jobs.worker import execute


async def submit(job):

    await publish(job)

    return job


async def run(job):

    await execute(job)
