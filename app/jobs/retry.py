import asyncio


async def retry(func, retries=3):

    error = None

    for _ in range(retries):

        try:

            return await func()

        except Exception as e:

            error = e

            await asyncio.sleep(2)

    raise error
