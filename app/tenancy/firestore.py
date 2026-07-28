from app.firebase.firestore import db
from app.tenancy.context import get_context

def collection(name: str):
    ctx = get_context()
    tenant_id = getattr(ctx, "tenant_id", None) if ctx else "default"
    return db.collection(name).where("tenantId", "==", tenant_id)
