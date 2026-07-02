from fastapi import Request
from fastapi.responses import JSONResponse

from app.rate_limit.limiter import allow


async def rate_limit_middleware(request: Request, call_next):

    user = "anonymous"

    if hasattr(request.state, "user"):
        user = request.state.user.get("uid", "anonymous")

    if not allow(user):

        return JSONResponse(
            status_code=429,
            content={
                "success": False,
                "message": "Rate limit exceeded."
            }
        )

    return await call_next(request)
