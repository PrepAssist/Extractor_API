from app.firebase.firestore import db
from app.firebase.collections import DOCUMENTS

def search_documents(
    tenant_id
):
    return db.collection(DOCUMENTS).where(
        "tenant_id",
        "==",
        tenant_id
    )
