from app.tenancy.context import get_context

def upload_path(filename: str):
    ctx = get_context()
    return f"{ctx.tenant_id}/{filename}"
