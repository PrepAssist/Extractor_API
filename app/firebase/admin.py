import firebase_admin
from firebase_admin import credentials
import json
from app.firebase.config import settings

_app = None

def get_firebase_app():
    global _app
    if _app is not None:
        return _app
    
    # Adding a try-except here so the server doesn't crash 
    # immediately if the JSON isn't placed yet.
    try:
        if settings.FIREBASE_SERVICE_ACCOUNT_JSON:
            cert_dict = json.loads(settings.FIREBASE_SERVICE_ACCOUNT_JSON)
            cred = credentials.Certificate(cert_dict)
        else:
            cred = credentials.Certificate(settings.GOOGLE_APPLICATION_CREDENTIALS)
            
        _app = firebase_admin.initialize_app(
            cred,
            {
                "projectId": settings.FIREBASE_PROJECT_ID,
                "storageBucket": settings.FIREBASE_STORAGE_BUCKET
            }
        )
    except Exception as e:
        print(f"Warning: Firebase initialization failed. Error: {e}")
        
    return _app
