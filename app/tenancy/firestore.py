from app.firebase.firestore import db
from app.tenancy.context import get_context

def collection(name: str):
    ctx = get_context()
    return db.collection(name).where("tenantId", "==", ctx.tenant_id)
