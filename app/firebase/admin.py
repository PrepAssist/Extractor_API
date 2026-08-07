import firebase_admin
from firebase_admin import credentials
import json
from app.firebase.config import settings

_app = None

def get_firebase_app():
    global _app
    if _app is not None:
        return _app
    
    try:
        import os
        # Try explicit service account JSON from env var first
        if settings.FIREBASE_SERVICE_ACCOUNT_JSON:
            cert_dict = json.loads(settings.FIREBASE_SERVICE_ACCOUNT_JSON)
            cred = credentials.Certificate(cert_dict)
        elif settings.GOOGLE_APPLICATION_CREDENTIALS and os.path.exists(settings.GOOGLE_APPLICATION_CREDENTIALS):
            cred = credentials.Certificate(settings.GOOGLE_APPLICATION_CREDENTIALS)
        elif os.path.exists("firebase-service-account.json"):
            cred = credentials.Certificate("firebase-service-account.json")
        else:
            # On Cloud Run: use Application Default Credentials (automatic, no JSON needed)
            import google.auth
            google_creds, _ = google.auth.default(
                scopes=["https://www.googleapis.com/auth/cloud-platform"]
            )
            cred = credentials.ApplicationDefault()

        _app = firebase_admin.initialize_app(
            cred,
            {
                "projectId": settings.FIREBASE_PROJECT_ID or "prepassist-v2",
                "storageBucket": settings.FIREBASE_STORAGE_BUCKET or "prepassist-v2.firebasestorage.app"
            }
        )
    except Exception as e:
        print(f"Warning: Firebase initialization failed. Error: {e}")
        
    return _app
