import time

from fastapi import Request


async def request_timer(

    request: Request,

    call_next

):

    start = time.time()

    response = await call_next(request)

    response.headers["X-Time"] = str(

        time.time() - start

    )

    return response
