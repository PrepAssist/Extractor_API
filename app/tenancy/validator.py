from fastapi import HTTPException
from app.tenancy.permissions import same_tenant

def validate(tenant_id: str):
    if not same_tenant(tenant_id):
        raise HTTPException(
            status_code=403,
            detail="Tenant access denied"
        )
