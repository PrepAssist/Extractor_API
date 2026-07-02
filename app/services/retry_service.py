import asyncio


async def retry(

    func,

    retries=3

):

    last_error = None

    for _ in range(retries):

        try:

            return await func()

        except Exception as e:

            last_error = e

            await asyncio.sleep(1)

    raise last_error
