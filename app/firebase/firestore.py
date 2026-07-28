from firebase_admin import firestore
from app.firebase.admin import get_firebase_app

_db = None

def get_db():
    global _db
    if _db is not None:
        return _db
    try:
        get_firebase_app()
        _db = firestore.client()
    except Exception as e:
        print(f"Warning: Firestore client initialization failed: {e}")
        _db = None
    return _db

class _FirestoreProxy:
    def __getattr__(self, name):
        client = get_db()
        if client is None:
            raise RuntimeError("Firestore DB client is not initialized.")
        return getattr(client, name)

    def __bool__(self):
        return get_db() is not None

db = _FirestoreProxy()

