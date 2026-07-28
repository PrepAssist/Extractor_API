from app.tenancy.context import get_context

def same_tenant(tenant_id: str):
    ctx = get_context()
    current_tenant = getattr(ctx, "tenant_id", None) if ctx else "default"
    return current_tenant == tenant_id
