from app.tenancy.context import get_context

def create_job_payload(data):
    ctx = get_context()
    payload = dict(data)
    payload["tenantId"] = getattr(ctx, "tenant_id", "default") if ctx else "default"
    payload["userId"] = getattr(ctx, "user_id", "unknown") if ctx else "unknown"
    return payload
