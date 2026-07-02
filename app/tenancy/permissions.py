from app.tenancy.context import get_context

def same_tenant(tenant_id: str):
    ctx = get_context()
    return ctx.tenant_id == tenant_id
