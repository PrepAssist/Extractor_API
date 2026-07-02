from app.tenancy.context import get_context

def create_job_payload(data):
    ctx = get_context()
    payload = dict(data)
    payload["tenantId"] = ctx.tenant_id
    payload["userId"] = ctx.user_id
    return payload
