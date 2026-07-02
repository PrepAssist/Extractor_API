import asyncio

from app.jobs.queue import consume

from app.jobs.worker import execute

from app.observability.logger import logger


class Scheduler:

    async def start(self):

        logger.info("Job Scheduler Started")

        while True:

            job = await consume()

            await execute(job)


scheduler = Scheduler()

# Later this will become
# Google Pub/Sub Subscriber
# ↓
# Cloud Run Worker
