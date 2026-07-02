import asyncio

queue = asyncio.Queue()


async def publish(job):

    await queue.put(job)


async def consume():

    return await queue.get()
