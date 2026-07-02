from fastapi import Request
from app.tenancy.manager import tenant_manager

async def tenancy_middleware(request: Request, call_next):
    if hasattr(request.state, "user") and request.state.user:
        tenant_manager.initialize(request.state.user)
    
    response = await call_next(request)
    return response
