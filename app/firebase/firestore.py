from firebase_admin import firestore
from app.firebase.admin import get_firebase_app

get_firebase_app()

# Fallback in case initialization fails locally without JSON
try:
    db = firestore.client()
except Exception:
    db = None
