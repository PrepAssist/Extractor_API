from firebase_admin import storage
from app.firebase.admin import get_firebase_app

get_firebase_app()

try:
    bucket = storage.bucket()
except Exception:
    bucket = None
