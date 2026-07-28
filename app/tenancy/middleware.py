from fastapi import Request
from app.tenancy.manager import tenant_manager

async def tenancy_middleware(request: Request, call_next):
    user = getattr(request.state, "user", None)
    if user:
        tenant_manager.initialize(user)
    
    response = await call_next(request)
    return response
