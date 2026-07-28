from app.tenancy.context import get_context

def upload_path(filename: str):
    ctx = get_context()
    tenant_id = getattr(ctx, "tenant_id", None) if ctx else None
    if not tenant_id:
        tenant_id = "default"
    return f"{tenant_id}/{filename}"
